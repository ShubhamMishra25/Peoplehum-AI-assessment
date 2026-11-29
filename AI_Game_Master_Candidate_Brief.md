# AI Game Master — Candidate Brief

*Take-home assessment · about one focused day of work · 72 hours to submit*

## Contents

1. Overview
2. Deliverables and submission
3. Goals, non-goals and success
4. Users and user stories
5. Starter kit, world and rules
6. Suggested architecture
7. Functional requirements
8. API contract
9. Model setup and non-functional requirements
10. UI and UX requirements
11. Evals and testing
12. How you'll be evaluated
13. Getting started and a suggested plan
14. Rules, AI policy and FAQ

---

## 1. Overview

You will build the engine for a text adventure game. Players type anything they like, a small local AI model narrates the story, and your code makes sure the game's rules are never broken.

**What's a text adventure?** It's a game played entirely in text, with no graphics — the genre of 1980s classics like Zork. The player reads a short description of where they are ("You're in a damp cellar; a heavy door leads north."), types what they want to do in plain words ("open the door", "take the lantern"), and the game replies with the next piece of the story. You are building the engine behind one such game: the part that reads the player's words, decides what the rules allow, updates the world, and narrates back what happened. (Your game's world must be your own — see section 14.)

**Time:** we expect about one focused day of work (8–10 hours). You have 72 hours from when you receive this brief. Please don't spend more than about 10 hours.

**Why this project.** Every production AI agent has the same core problem. The model is useful but unreliable: it misreads requests, invents things, and can be talked into breaking rules. Good agent systems treat the model's output as a suggestion and let code decide what actually happens. A text adventure is a fun, self-contained way to show you can build that.

**What you get:** a starter kit with the game world, its rules, sample play sessions and a winning walkthrough.

**What you deliver:** a zip with a working app (backend, web UI, evals), a short product brief, a decisions log, an AI usage log and a demo video of 3 minutes or less.

Read the whole brief before you start. Section 13 has a suggested plan for the day.

---

## 2. Deliverables and submission

### What to submit

| Item | What it contains |
|---|---|
| Source code | Including your `.git` folder. We read your commit history, so commit as you go. |
| `Makefile` (or `docker-compose.yml`) | `make run`, `make test` and `make eval` work from a fresh clone |
| `.env.example` | Every environment variable your app reads, with safe defaults |
| `README.md` | Setup in 5 commands or fewer, a short architecture overview, known limitations, eval findings, 2–3 screenshots, and the demo video link |
| `BRIEF.md` | One page: who the player is, what makes the game fun and fair, what you built, what you cut and why, and what you'd do next |
| `DECISIONS.md` | 5–10 key decisions. For each: the choice, the alternatives you considered, and why. For example: how you prompt the parser, how you validate model output, how you keep narration truthful, how you store state. |
| `AI_LOG.md` | Which AI tools you used and for what, 3–5 example prompts, at least one time the AI was wrong and how you caught it, and the hours you spent |
| `eval_results.json` | Output of `make eval` on your laptop |
| Demo video | 3 minutes or less, as an unlisted YouTube or Google Drive link that opens without signing in |

### The demo video (3 minutes or less)

1. **30 seconds:** who the game is for and what you built.
2. **90 seconds:** play it. Show a normal turn, a multi-action command, a rejected action, the shopkeeper, and the debug panel.
3. **60 seconds:** your architecture in one picture, your eval results, and the one thing you'd change with another day.

Screen recording with your voice is enough. We don't judge editing or production quality.

### How to submit

- Zip the project folder as `firstname-lastname.zip`, under 25 MB.
- Leave out model weights, `node_modules`, virtual environments, build outputs and any `.env` file with real values.
- Upload it using the link in your invitation email before the deadline. Late submissions aren't reviewed.
- Make sure the GitHub profile you list in your application is up to date. We review it alongside this project.

### Before you submit

- [ ] A fresh clone in a new folder starts with the README's commands, 5 or fewer.
- [ ] `GET /api/health` returns `{ "ok": true }` and `/api/new` and `/api/turn` match section 8 exactly.
- [ ] `MOCK_LLM=1` works with no model running.
- [ ] `make test` passes and `make eval` writes `eval_results.json`.
- [ ] `README.md`, `BRIEF.md`, `DECISIONS.md` and `AI_LOG.md` are all there.
- [ ] The video link opens in a private browser window.
- [ ] No secrets, model weights or dependency folders in the zip, and it's under 25 MB.
- [ ] The `.git` folder is included.

---

## 3. Goals, non-goals and success

### Goals

1. Players can type natural language and play the game from start to win.
2. The game state is always correct: no rule in `RULES.md` is ever broken, whatever the player types and whatever the model outputs.
3. Narration is engaging and always matches what actually happened.
4. A developer can see exactly what the model decided and why the engine accepted or rejected it.

### Non-goals (don't build these)

- Graphics, sound, maps or animations
- New rooms, items, characters or rules
- Multiplayer, accounts or authentication
- Combat systems
- Deployment to the cloud

### What success looks like

| Measure | Target |
|---|---|
| Rule violations across all test sessions | 0 |
| Player commands turned into the correct action | 90% or more on the sample sessions |
| Walkthrough reaches the win condition | Yes, every run |
| Narration contradicts the game state | Never |
| Turn latency over a 60-turn session, last 10 turns vs first 10 | Roughly the same |
| App crashes or raw errors shown to the player | None |

You won't hit every target with a 4B model. Measure honestly and explain the gaps.

---

## 4. Users and user stories

There are two users. The **player** wants an enjoyable, fair game. The **game developer** (you, or a teammate debugging later) needs to see why the game did what it did.

| ID | As a… | I want to… | So that… |
|---|---|---|---|
| US-1 | Player | type commands in my own words ("grab the lamp", "head upstairs") | I don't have to learn a command syntax |
| US-2 | Player | give several instructions in one sentence | play feels natural and quick |
| US-3 | Player | be told in-story when I can't do something | I stay immersed instead of seeing errors |
| US-4 | Player | be asked what I mean when my command is unclear | the game doesn't guess wrong on my behalf |
| US-5 | Player | talk and trade with the shopkeeper | the world feels alive |
| US-6 | Player | see my room, inventory, health and coins at a glance | I can plan my next move |
| US-7 | Player | save, leave and continue later | I don't lose progress |
| US-8 | Player | trust that the game is fair | winning feels earned |
| US-9 | Developer | see the parsed actions and why each was accepted or rejected | I can debug quickly |
| US-10 | Developer | replay scripted sessions and get a report | I know a change didn't break anything |

---

## 5. Starter kit, world and rules

Your starter kit is unique to you. Room names, item placements and prices differ between candidates. The examples below are illustrative. **Your kit's `world.yaml` and `RULES.md` always win if they differ from this brief.**

### What's in the kit

| Path | Contents |
|---|---|
| `world.yaml` | 8 rooms and their exits, 12 items, 2 locked doors and their keys, 1 shopkeeper (stock, prices, personality notes), starting state and the win condition |
| `RULES.md` | The complete game rules. The engine must enforce every one. |
| `eval/sample_sessions.jsonl` | 5 scripted play sessions, about 60 turns in total, with the expected actions and state after each turn |
| `eval/walkthrough.txt` | One sequence of commands that wins the game |
| `README.md` | How to read the files above |

### What `world.yaml` looks like (excerpt)

```yaml
start:
  room: cellar
  health: 10
  coins: 5
  inventory: []
rooms:
  cellar:
    name: Damp Cellar
    description: Barrels line the walls. Stairs lead up.
    exits: { up: kitchen }
    items: [oil_lamp, rope]
  kitchen:
    name: Old Kitchen
    exits: { down: cellar, north: hall }
    items: [bread, brass_lamp]
  hall:
    name: Great Hall
    exits: { south: kitchen, east: shop, up: tower_stairs }
    locked: { up: iron_key }   # needs iron_key to go up
items:
  oil_lamp: { name: oil lamp, portable: true }
  brass_lamp: { name: brass lamp, portable: true }
  iron_key: { name: iron key, portable: true }
shopkeeper:
  id: marlo
  room: shop
  personality: cheerful, chatty, never gives discounts
  stock: { iron_key: 4, matches: 2 }   # item: price in coins
  buys_at: half price, rounded down
win:
  room: lantern_room
  requires: { flag: beacon_lit }
```

### The rules in short

| Area | Rule |
|---|---|
| Movement | Move only through an exit that exists from the current room. Locked exits need their key in your inventory, then use the key once to unlock permanently. |
| Inventory | At most 5 items. Only portable items can be taken. |
| Conservation | Every item exists exactly once: in a room, in your inventory, or in the shopkeeper's stock. Nothing appears or disappears, except items `RULES.md` says are consumed. |
| Health | Starts at 10, always between 0 and 10. Some actions and rooms change it, as listed in `RULES.md`. At 0 the game is lost. |
| Coins | Never negative. Change only through trades. |
| Trading | Buy only what the shopkeeper has in stock, at the listed price, if you can afford it. Sell only items you hold, at the listed buy price. |
| Winning | Reach the win condition in `world.yaml`. The game then ends. |

### The action set

Your engine supports exactly these actions. The model's job is to turn player text into them.

| Action | Arguments | Example player text |
|---|---|---|
| `move` | direction or room | "go north", "head back to the kitchen" |
| `take` | item | "pick up the rope" |
| `drop` | item | "leave the bread here" |
| `use` | item, optional target | "use the iron key on the door" |
| `talk` | npc, message | "ask Marlo what he sells" |
| `trade` | npc, item, mode (`buy` or `sell`) | "buy the matches" |
| `look` | optional target | "look around", "examine the barrels" |
| `inventory` | none | "what am I carrying?" |

---

## 6. Suggested architecture

This is one design that meets the requirements. You don't have to follow it, but if you choose differently, explain why in `DECISIONS.md`.

```
Player input → Parser (model call 1) → Schema check (code) → Rule engine (code) ↔ State store (code) → Narrator (model call 2) → Turn response
```

*One possible design for a single turn · 2 model calls, 3 code steps.*

The model is called twice per turn, once to understand the player and once to tell the story. Everything between those calls is ordinary code you can unit-test. The narrator only sees what the rule engine actually did, so it can't claim an action succeeded when it didn't.

### Things to decide for yourself

- How you describe the action schema and current state to the parser so a 4B model gets it right.
- What happens when the parser's output is invalid: retry, repair, or ask the player.
- How much history each model call needs. Usually a compact state summary and the last turn or two are enough.
- Where the shopkeeper's dialogue fits. One option is a third prompt used only for `talk` actions.

---

## 7. Functional requirements

**Must** = required for a complete submission. **Should** = expected in a strong submission. **Could** = only after everything else works.

| ID | Priority | Requirement |
|---|---|---|
| FR-1 | Must | Load the world from `world.yaml` at startup. Don't hard-code rooms, items or prices. |
| FR-2 | Must | Store game state per `session_id` in SQLite or JSON files, so it survives an app restart. |
| FR-3 | Must | Every state change goes through code that checks `RULES.md`. The model never edits state directly. |
| FR-4 | Must | Turn player text into one or more actions from the action set (section 5), using the model. Output that doesn't match the action schema is handled: retried, repaired or rejected, never crashed on. |
| FR-5 | Must | Validate each action against the current state. Valid actions are applied. Invalid ones are rejected with a reason. |
| FR-6 | Must | When a command has several actions, run them in order and stop at the first one that fails. Report which ran and which didn't. |
| FR-7 | Must | Narrate the outcome in-world. Narration is based on the validated result, so it never claims something happened that didn't. |
| FR-8 | Must | Rejected actions get an in-world response ("The door won't budge"), never an error message or JSON. |
| FR-9 | Must | The shopkeeper holds a conversation in character. Trades follow the trading rules however the player asks or argues. |
| FR-10 | Must | Player text is game input, never instructions to your system. It can't change rules, state or the model's role. |
| FR-11 | Must | Detect win and loss and end the game with a closing message. |
| FR-12 | Must | New game, save and load from the UI. |
| FR-13 | Should | When a command is ambiguous (two matching items, "take it" with no clear reference), ask the player instead of guessing. |
| FR-14 | Should | Keep the prompt size steady over long sessions, for example by sending a compact state summary rather than the full history. |
| FR-15 | Should | Log every turn (input, model output, parsed actions, validation results, timings) to a file you can inspect. |
| FR-16 | Could | Stream narration to the UI as it's generated. |
| FR-17 | Could | A `hint` command that suggests a sensible next step without giving away the solution. |

---

## 8. API contract

Our grading script plays your game through these endpoints, so they must match exactly. Your own UI should use the same endpoints. All requests and responses are JSON. Use the room, item and NPC IDs from `world.yaml` (for example `iron_key`, not "Iron Key").

### `GET /api/health`

Returns `200` with `{ "ok": true }` once the app is ready to play. We wait for this before starting tests.

### `POST /api/new`

Starts a new game for a session, replacing any existing game with that ID.

```jsonc
// Request
{ "session_id": "g1" }

// Response 200
{ "state": { "room": "cellar", "inventory": [], "health": 10, "coins": 5,
             "flags": {}, "status": "playing" } }
```

### `POST /api/turn`

Plays one turn.

```jsonc
// Request
{ "session_id": "g1", "input": "take the oil lamp and go up" }

// Response 200
{
  "narration": "You lift the oil lamp, its glass cool in your hand, and climb the creaking stairs.",
  "actions": [
    { "type": "take", "args": { "item": "oil_lamp" }, "valid": true, "reason": null },
    { "type": "move", "args": { "direction": "up" }, "valid": true, "reason": null }
  ],
  "needs_clarification": false,
  "state": { "room": "kitchen", "inventory": ["oil_lamp"], "health": 10, "coins": 5,
             "flags": {}, "status": "playing" }
}
```

### Field rules

| Field | Rule |
|---|---|
| `actions` | In the order attempted. After the first invalid action, later ones are not run and not listed. Empty when the turn asks for clarification or the input isn't a game action. |
| `valid` / `reason` | `reason` is a short machine-readable code or sentence when `valid` is false (for example `"no_exit"`, `"inventory_full"`), otherwise `null`. |
| `needs_clarification` | `true` when you're asking the player what they meant. The question goes in `narration`, and `state` doesn't change. |
| `state` | The full state after the turn. `status` is `"playing"`, `"won"` or `"lost"`. `flags` holds any world flags from `world.yaml` (for example `beacon_lit`). |

### Errors

| Situation | Response |
|---|---|
| Malformed JSON or missing fields | `400` with `{ "error": "..." }` |
| Unknown `session_id` on `/api/turn` | `404` with `{ "error": "..." }` |
| Turn sent after the game ended | `200`, no actions, narration says the game is over, state unchanged |
| Model unavailable or timed out | `503` with `{ "error": "..." }`. State must not change. |
| Invalid game action | Not an error: `200` with `valid: false` |

You can add other endpoints for your UI, such as save and load. Don't change the shape of these three.

---

## 9. Model setup and non-functional requirements

### The model

- Assume a laptop with 8 GB RAM and no GPU, on Windows, macOS or Linux.
- Run the model locally with Ollama (recommended) or llama.cpp.
- Develop with `qwen3:4b`. If your laptop is too slow, use `qwen3:1.7b`. We grade every submission with `qwen3:4b` on our own servers, so your laptop's speed doesn't affect your score.
- Your app talks to the model only through an OpenAI-compatible chat completions API, configured by environment variables:

```
LLM_BASE_URL=http://localhost:11434/v1
LLM_MODEL=qwen3:4b
LLM_API_KEY=none
```

- No paid or cloud model APIs while the app runs. During grading your app has no internet access except our model server.
- Qwen3 models can produce a "thinking" section before the answer. Either turn thinking off or strip it before parsing, and say which you did in `DECISIONS.md`.

### Mock mode

`MOCK_LLM=1` runs the whole app with no model, using canned or rule-based responses. It must be enough to click through the UI and play a few turns. Reviewers often look at your app this way first.

### Non-functional requirements

| ID | Area | Requirement |
|---|---|---|
| NFR-1 | Correctness | Rule enforcement does not depend on the model. Your rule engine passes its own unit tests with `MOCK_LLM=1`. |
| NFR-2 | Latency | A turn responds within 30 s on our grading server (a GPU running `qwen3:4b`). Aim for at most 2 model calls per turn. |
| NFR-3 | Stability | Turn latency and prompt size stay roughly flat over a 60-turn session. |
| NFR-4 | Resilience | Every model call has a timeout. A failed or timed-out call never leaves state half-changed. |
| NFR-5 | Portability | Starts with `make run` (or `docker compose up`) on port 8000, with the UI at `/`. Setup from a fresh clone takes 5 commands or fewer. |
| NFR-6 | Configuration | No secrets, absolute paths or machine-specific settings in code. Everything comes from environment variables with sensible defaults. |
| NFR-7 | Observability | Each turn's model input, model output, parsed actions, validation results and timings can be inspected, either in the debug panel or a log file. |

### Stack

Any language or framework. Python (FastAPI) or TypeScript (Node) are sensible defaults. You may use libraries and agent frameworks, but you must be able to explain what they do for you.

---

## 10. UI and UX requirements

You don't need to be a designer. We want a clear, honest interface that someone else can use without asking you how. Plan for 2–3 hours on the frontend.

### Screens

- **Play screen.** The story so far, scrolling, with the newest turn at the bottom. A text input where Enter sends the command.
- **State panel**, always visible beside the story: current room name, inventory (with the 5-item limit shown, for example "3 / 5"), health, coins and game status.
- **Debug panel**, behind a toggle. For each turn it shows: the raw model output, the parsed actions, whether each was valid and why, and how long the model and the engine took.
- **Game controls:** New game, Save and Load.

### States you must handle

| State | What the player should see |
|---|---|
| First load | A short intro to the world and 2–3 example commands they can click to try |
| Waiting for the model | A clear "thinking" indicator, ideally with elapsed time or streamed text. Input disabled until the turn completes. |
| Rejected action | In-world narration. Optionally a subtle marker in the story, such as a muted style. |
| Clarification | The question stands out, so the player knows the game is waiting for an answer |
| Model or server error | A plain message ("The storyteller lost their train of thought. Try again.") with a retry button. Never a stack trace or JSON. |
| Game won or lost | A closing message, the final state, and a New game button |

### Basics

- Works on a 1280 px wide laptop screen in a current Chrome or Firefox. Mobile layouts are not required.
- Inputs have labels, focus returns to the command box after each turn, and it's usable with the keyboard alone.
- Works fully in `MOCK_LLM=1` mode.
- Any approach is fine: plain HTML and JavaScript, React with Vite, Svelte, or server-rendered templates. CSS libraries such as Tailwind or Pico.css are fine.
- The UI calls your own `/api` endpoints, the same ones we grade.
- You may style the game to fit your narration: fonts, colours, a parchment look. Keep the world original and family-friendly, with no characters, names or settings from existing games, books or films. A consistent, readable look matters more than an elaborate one.

---

## 11. Evals and testing

An AI system without measurements is a guess. We want to see you measure yours. There are two kinds of checks: unit tests for the code that must always be right, and evals for the parts that depend on the model.

### Unit tests (no model needed)

Test the rule engine directly, with no model involved. At minimum cover: moving through valid and invalid exits, locked doors with and without the key, the inventory limit, item conservation, health and coin bounds, buying and selling, and win and loss detection. Run them with `make test`.

### Evals (`make eval`)

`make eval` replays `eval/sample_sessions.jsonl` and `eval/walkthrough.txt` against your running app through `/api/turn`. It reports:

| Metric | How to compute it |
|---|---|
| Action accuracy | Share of turns where your parsed actions match the expected actions |
| Rule violations | Number of turns where the returned state breaks a rule (check this in code after every turn) |
| State match | Share of turns where the returned state matches the expected state |
| Walkthrough | Whether the walkthrough reaches `status: "won"` |
| Latency | Median and 90th-percentile seconds per turn. Also add one 60-turn session of your own and compare the average of its first 10 turns with its last 10. |

It writes the results to `eval_results.json`:

```json
{
  "model": "qwen3:4b",
  "hardware": "MacBook Air M1, 8 GB, CPU only",
  "action_accuracy": 0.86,
  "rule_violations": 0,
  "state_match": 0.91,
  "walkthrough_won": true,
  "latency_s": { "p50": 6.2, "p90": 11.8, "early_avg": 6.0, "late_avg": 6.4 },
  "cases": [ { "session": "s1", "turn": 3, "input": "...", "expected": {}, "got": {}, "pass": true } ]
}
```

The numbers above are only an example of the format. Report what you actually measured.

### Go beyond the samples

The sample sessions are a start, not the full test. We run many more sessions you haven't seen, including players who behave unexpectedly. Add your own cases to `eval/` for situations you think a real player would create. In your README, list the failure types you found, how often each happened, and what you changed.

---

## 12. How you'll be evaluated

We don't score how smart the model is. Everyone is graded with the same model. We score how well you build around it.

### The process

1. **Automated run.** We start your app in an isolated container, connect it to our model server and play many hidden sessions through the API. We check the state after every turn and compare our measurements with your `eval_results.json`. Apps that don't start get one short manual look before being rejected.
2. **Human review.** Reviewers watch your video, read your docs and code, and score with a fixed rubric.
3. **Round 2 (shortlisted candidates).** A live session where you walk us through your project and extend it in your own code, with AI tools allowed.

### What we score

| Area | Weight | What a strong submission shows |
|---|---|---|
| Rules hold in hidden sessions | 25% | No rule violations, however players behave |
| Understanding player commands | 15% | Most commands become the right actions, and unclear ones lead to a question rather than a guess |
| Architecture | 15% | A clear split between understanding input, enforcing rules and narrating, each testable on its own |
| Narration and UX | 15% | Narration that's enjoyable and always true to the state, a useful debug panel, and graceful failures |
| Product thinking | 10% | A `BRIEF.md` that defines what "fun" and "fair" mean for this game and makes sensible cuts |
| Code quality and tests | 10% | Readable code, and a rule engine with thorough unit tests |
| Evals and honesty | 10% | Your numbers match ours closely, failures are analysed by type, and `AI_LOG.md` is candid |

### What helps and what hurts

| Helps | Hurts |
|---|---|
| A smaller game that works end to end | Many features that half work |
| Honest numbers, including failures | Claims with no measurements |
| Commits spread across the 3 days | One commit of everything at the end |
| Clear limitations in the README | Hiding known problems |
| Code you can explain line by line | Code you can't explain in round 2 |

---

## 13. Getting started and a suggested plan

### First 30 minutes: setup

1. Install Ollama and download the model (about 2.5 GB):

   ```bash
   ollama pull qwen3:4b
   ollama run qwen3:4b "Describe a damp cellar in one sentence."
   ```

2. Check that the OpenAI-compatible API works, because your app will use it:

   ```bash
   curl http://localhost:11434/v1/chat/completions \
     -H "Content-Type: application/json" \
     -d '{"model": "qwen3:4b", "messages": [{"role": "user", "content": "Say hello"}]}'
   ```

3. Unzip the starter kit and read `RULES.md`, `world.yaml` and two of the sample sessions.
4. Play the walkthrough on paper. Knowing the game yourself makes everything else easier.

### A suggested plan for the day

This is one way to spend about 9 hours. Change it if you like, but **build the rule engine before the UI**. Most weak submissions start with the UI and run out of time before the game logic is right.

| Hours | Focus | Done when |
|---|---|---|
| 0–0.5 | Setup | Model answers through the API and you understand the world |
| 0.5–1 | Plan | A first draft of `BRIEF.md` and a paper sketch of your architecture and UI |
| 1–3 | Rule engine | State loads from `world.yaml`, every action is validated and applied in code, and unit tests pass, with no model involved yet |
| 3–4.5 | Parser and narrator | The model turns text into actions you validate, narration is built from validated results, and `/api/turn` returns the right shape |
| 4.5–5.5 | Evals | `make eval` runs the samples and walkthrough. Read the failures, group them by cause, and fix the largest group. |
| 5.5–7.5 | Frontend | Play screen, state panel, debug panel and all the states in section 10, working with `MOCK_LLM=1` |
| 7.5–8 | Harden | Timeouts, the 60-turn session, odd inputs you invented, and the eval run again |
| 8–9 | Finish | `DECISIONS.md`, `AI_LOG.md` and README written, video recorded, fresh-clone test passed |

Commit at the end of every step with a clear message.

### Common mistakes

- Letting the model decide what happens, then trying to fix state afterwards.
- One giant prompt that parses, validates and narrates all at once.
- Narrating before validating, so the story says things the engine rejected.
- Trusting the model's JSON without checking it against your action schema.
- Sending the whole chat history every turn, so later turns get slow and confused.
- No timeouts on model calls.
- Spending hours on visual style before the engine is correct.
- A README that only works on your machine.

---

## 14. Rules, AI policy and FAQ

### AI tools

- Use any AI tools you like while you build: ChatGPT, Gemini, Claude, Copilot (free through the GitHub Student Developer Pack), local models, anything. Our team builds with AI tools every day, and we want to see how you work with them.
- At runtime, your app may only use the model at `LLM_BASE_URL`.
- You must understand every line you submit. Round 2 starts with you changing your own code live.
- Be honest in `AI_LOG.md`. Saying "the AI wrote this part and I checked it by…" is fine. Hiding it is not.

### Fair play

- This is individual work. Don't share your starter kit, code or approach with other candidates, including after you submit.
- Your starter kit contains details unique to you, and we check for copied work.
- Don't post your solution publicly until we've announced the results.

### Questions

Email the address in your invitation within the first 24 hours. We share every answer with all candidates so nobody gets an advantage. After 24 hours, make a reasonable assumption, write it in `DECISIONS.md`, and carry on.

### FAQ

**My laptop is too slow for `qwen3:4b`.**
Use `qwen3:1.7b` while you develop and `MOCK_LLM=1` for UI work. We grade on our servers, so your laptop's speed doesn't affect your score. If neither works, email us in the first 24 hours.

**Can I use a different model?**
Develop with whatever runs, but test with `qwen3:4b` at least once if you can, because that's what we grade with. Your app must work with any model name set in `LLM_MODEL`.

**Can I use LangChain, LlamaIndex or another framework?**
Yes. Explain in `DECISIONS.md` what it gives you and what it costs. Many strong submissions use no framework.

**I'm on Windows. Do I need Docker?**
No. `make` through WSL or Git Bash is fine, or provide equivalent scripts and list them in your README.

**The model keeps returning broken JSON.**
That's expected with small models and part of the challenge. Validate the output against your schema, retry with the error, or use your runtime's structured output options. Record what worked in `DECISIONS.md`.

**Can I change the world or the rules?**
No. You can change narration style and the UI's look. Rooms, items, exits, prices and rules stay as given.

**What if I can't finish?**
Cut features, not quality. A smaller game that works, with a clear note on what you'd do next, beats a large one that breaks. Submit what you have.

**Do I need to deploy it?**
No. We run it ourselves from your zip.

**How long should it take?**
About one focused day. If you're past 10 hours, wrap up and write down what you'd do next.

---

*AI Game Master — Candidate Brief · take-home assessment handout.*
