(() => {
  const SESSION_KEY = "agm_active_session_id";
  const EXAMPLE_COMMANDS = [
    "look around",
    "take the oil lamp and go up",
    "what am I carrying?",
  ];

  const els = {
    workspace: document.getElementById("workspace"),
    sessionBadge: document.getElementById("session-badge"),
    storyLog: document.getElementById("story-log"),
    thinkingBar: document.getElementById("thinking-bar"),
    thinkingTimer: document.getElementById("thinking-timer"),
    gameoverBanner: document.getElementById("gameover-banner"),
    gameoverText: document.getElementById("gameover-text"),
    commandForm: document.getElementById("command-form"),
    commandInput: document.getElementById("command-input"),
    btnSend: document.getElementById("btn-send"),
    btnNew: document.getElementById("btn-new"),
    btnGameoverNew: document.getElementById("btn-gameover-new"),
    btnSave: document.getElementById("btn-save"),
    btnLoad: document.getElementById("btn-load"),
    btnDebug: document.getElementById("btn-debug"),
    btnClearDebug: document.getElementById("btn-clear-debug"),
    debugPanel: document.getElementById("debug-panel"),
    debugList: document.getElementById("debug-list"),
    statusBadge: document.getElementById("status-badge"),
    stateRoom: document.getElementById("state-room"),
    stateRoomDesc: document.getElementById("state-room-desc"),
    stateHealth: document.getElementById("state-health"),
    healthFill: document.getElementById("health-fill"),
    stateCoins: document.getElementById("state-coins"),
    invCount: document.getElementById("inv-count"),
    stateInventory: document.getElementById("state-inventory"),
    stateRoomItems: document.getElementById("state-room-items"),
    stateExits: document.getElementById("state-exits"),
    shopSection: document.getElementById("shop-section"),
    shopName: document.getElementById("shop-name"),
    shopStock: document.getElementById("shop-stock"),
    saveModal: document.getElementById("save-modal"),
    saveForm: document.getElementById("save-form"),
    saveSlotInput: document.getElementById("save-slot-input"),
    saveFeedback: document.getElementById("save-feedback"),
    loadModal: document.getElementById("load-modal"),
    loadList: document.getElementById("load-list"),
  };

  let sessionId = null;
  let isBusy = false;
  let timerHandle = null;
  let lastFailedCommand = null;

  function makeSessionId() {
    const suffix = Math.random().toString(36).slice(2, 7);
    return `play_${suffix}`;
  }

  function scrollStoryToBottom() {
    els.storyLog.scrollTop = els.storyLog.scrollHeight;
  }

  function appendEntry(className, htmlContent) {
    const div = document.createElement("div");
    div.className = `entry ${className}`;
    div.innerHTML = htmlContent;
    els.storyLog.appendChild(div);
    scrollStoryToBottom();
    return div;
  }

  function escapeHtml(str) {
    return String(str)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function renderIntro(detail) {
    els.storyLog.innerHTML = "";
    const chipsHtml = EXAMPLE_COMMANDS.map(
      (cmd) => `<button type="button" class="chip-btn" data-cmd="${escapeHtml(cmd)}">${escapeHtml(cmd)}</button>`
    ).join("");
    appendEntry(
      "entry-intro",
      `<h2>Welcome to the Old Lighthouse</h2>
       <p>You wake in the <strong>${escapeHtml(detail.room_name)}</strong>. ${escapeHtml(detail.room_description)}</p>
       <p style="margin-top:0.45rem;">Type any command in plain English, or click an example to start:</p>
       <div class="example-chips">${chipsHtml}</div>`
    );
  }

  function renderStatePanel(detail) {
    const st = detail.state;
    els.sessionBadge.textContent = detail.session_id;
    els.stateRoom.textContent = detail.room_name;
    els.stateRoomDesc.textContent = detail.room_description;

    els.stateHealth.textContent = st.health;
    els.healthFill.style.width = `${Math.max(0, Math.min(100, st.health * 10))}%`;
    els.healthFill.style.background = st.health <= 3 ? "var(--danger)" : "var(--ok)";
    els.stateCoins.textContent = st.coins;

    els.statusBadge.textContent = st.status;
    els.statusBadge.className = `badge badge-${st.status}`;

    els.invCount.textContent = `${st.inventory.length} / 5`;
    els.stateInventory.innerHTML =
      detail.inventory_details.length > 0
        ? detail.inventory_details.map((it) => `<li class="pill">${escapeHtml(it.name)}</li>`).join("")
        : `<li class="muted">Empty</li>`;

    els.stateRoomItems.innerHTML =
      detail.room_items.length > 0
        ? detail.room_items.map((it) => `<li class="pill">${escapeHtml(it.name)}</li>`).join("")
        : `<li class="muted">Nothing lying around</li>`;

    els.stateExits.innerHTML = detail.exits
      .map(
        (ex) =>
          `<li class="exit-row">
             <span><strong>${escapeHtml(ex.direction)}</strong> → ${escapeHtml(ex.room_name)}</span>
             <span class="muted">${ex.locked ? "Locked" : "Open"}</span>
           </li>`
      )
      .join("");

    if (detail.shopkeeper) {
      els.shopSection.classList.remove("hidden");
      els.shopName.textContent = detail.shopkeeper.name;
      els.shopStock.innerHTML =
        detail.shopkeeper.stock.length > 0
          ? detail.shopkeeper.stock
              .map(
                (it) =>
                  `<li class="exit-row"><span>${escapeHtml(it.name)}</span><span>${it.price} coins</span></li>`
              )
              .join("")
          : `<li class="muted">Sold out</li>`;
    } else {
      els.shopSection.classList.add("hidden");
    }

    const gameOver = st.status !== "playing";
    els.gameoverBanner.classList.toggle("hidden", !gameOver);
    if (gameOver) {
      els.gameoverText.textContent =
        st.status === "won"
          ? "Victory! The lighthouse beacon shines across the sea."
          : "Game Over — your strength gave out.";
    }
    els.commandInput.disabled = gameOver || isBusy;
    els.btnSend.disabled = gameOver || isBusy;
  }

  function renderDebugLogs(logs) {
    els.debugList.innerHTML = "";
    if (!logs || logs.length === 0) {
      els.debugList.innerHTML = `<p class="muted">No turns recorded yet.</p>`;
      return;
    }
    logs.slice().reverse().forEach((entry, idx) => {
      const turnNum = logs.length - idx;
      const timings = entry.timings_ms || {};
      const results = entry.validation_results || [];
      const actionsSummary =
        results.length > 0
          ? results
              .map(
                (a) =>
                  `<div class="${a.valid ? "action-chip-ok" : "action-chip-fail"}">
                     ${a.valid ? "✓" : "✗"} <strong>${escapeHtml(a.type)}</strong>
                     ${escapeHtml(JSON.stringify(a.args))}
                     ${a.reason ? ` — <em>${escapeHtml(a.reason)}</em>` : ""}
                   </div>`
              )
              .join("")
          : `<div class="muted">${entry.needs_clarification ? "Clarification requested" : "No actions"}</div>`;

      const details = document.createElement("details");
      details.className = "debug-turn";
      if (idx === 0) details.open = true;
      details.innerHTML = `
        <summary>
          <span>#${turnNum}: ${escapeHtml(entry.input || "")}</span>
          <span class="muted">${timings.total_ms ?? "?"} ms</span>
        </summary>
        <div style="margin-top:0.45rem;">
          <div><strong>Validated actions:</strong></div>
          ${actionsSummary}
          <div style="margin-top:0.45rem;"><strong>Timings:</strong>
            parser ${timings.parser_ms ?? 0}ms · engine ${timings.engine_ms ?? 0}ms · narrator ${timings.narrator_ms ?? 0}ms
          </div>
          <div style="margin-top:0.45rem;"><strong>Raw parser output:</strong></div>
          <pre>${escapeHtml(entry.parser_raw_output || "(none)")}</pre>
          <div><strong>Raw narrator output:</strong></div>
          <pre>${escapeHtml(entry.narrator_raw_output || "(none)")}</pre>
        </div>
      `;
      els.debugList.appendChild(details);
    });
  }

  async function refreshSessionView() {
    const res = await fetch(`/api/session/${encodeURIComponent(sessionId)}`);
    if (!res.ok) return null;
    const detail = await res.json();
    renderStatePanel(detail);
    return detail;
  }

  async function refreshDebugLogs() {
    const res = await fetch(`/api/session/${encodeURIComponent(sessionId)}/logs`);
    if (!res.ok) return;
    const data = await res.json();
    renderDebugLogs(data.logs || []);
  }

  async function startNewGame() {
    sessionId = makeSessionId();
    localStorage.setItem(SESSION_KEY, sessionId);
    const res = await fetch("/api/new", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ session_id: sessionId }),
    });
    if (!res.ok) {
      appendEntry("entry-error", `<p>Could not start a new game. Please try again.</p>`);
      return;
    }
    const detail = await refreshSessionView();
    if (detail) renderIntro(detail);
    els.debugList.innerHTML = `<p class="muted">No turns recorded yet.</p>`;
    els.commandInput.focus();
  }

  function setWaiting(waiting) {
    isBusy = waiting;
    els.commandInput.disabled = waiting;
    els.btnSend.disabled = waiting;
    els.thinkingBar.classList.toggle("hidden", !waiting);
    if (waiting) {
      const start = performance.now();
      els.thinkingTimer.textContent = "0.0s";
      timerHandle = setInterval(() => {
        els.thinkingTimer.textContent = `${((performance.now() - start) / 1000).toFixed(1)}s`;
      }, 100);
    } else if (timerHandle) {
      clearInterval(timerHandle);
      timerHandle = null;
    }
  }

  async function sendCommand(text, { echoPlayer = true } = {}) {
    const cmd = text.trim();
    if (!cmd || isBusy) return;

    if (echoPlayer) {
      appendEntry("entry-player", `<p>${escapeHtml(cmd)}</p>`);
    }
    els.commandInput.value = "";
    setWaiting(true);

    try {
      const res = await fetch("/api/turn", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ session_id: sessionId, input: cmd }),
      });

      if (!res.ok) {
        lastFailedCommand = cmd;
        const errBox = appendEntry(
          "entry-error",
          `<p>The storyteller lost their train of thought. Try again.</p>
           <button type="button" class="btn btn-small retry-btn">Retry</button>`
        );
        errBox.querySelector(".retry-btn").addEventListener("click", () => {
          errBox.remove();
          sendCommand(lastFailedCommand, { echoPlayer: false });
        });
        return;
      }

      const data = await res.json();
      const anyRejected = (data.actions || []).some((a) => !a.valid);

      if (data.needs_clarification) {
        appendEntry(
          "entry-clarify",
          `<span class="entry-tag">Clarification needed</span>
           <p>${escapeHtml(data.narration)}</p>`
        );
      } else if (anyRejected) {
        appendEntry(
          "entry-rejected",
          `<span class="entry-tag">Action blocked</span>
           <p>${escapeHtml(data.narration)}</p>`
        );
      } else {
        appendEntry("entry-narrator", `<p>${escapeHtml(data.narration)}</p>`);
      }

      await refreshSessionView();
      await refreshDebugLogs();
    } catch (_err) {
      lastFailedCommand = cmd;
      const errBox = appendEntry(
        "entry-error",
        `<p>The storyteller lost their train of thought. Try again.</p>
         <button type="button" class="btn btn-small retry-btn">Retry</button>`
      );
      errBox.querySelector(".retry-btn").addEventListener("click", () => {
        errBox.remove();
        sendCommand(lastFailedCommand, { echoPlayer: false });
      });
    } finally {
      setWaiting(false);
      if (!els.commandInput.disabled) {
        els.commandInput.focus();
      }
    }
  }

  // Event bindings
  els.commandForm.addEventListener("submit", (e) => {
    e.preventDefault();
    sendCommand(els.commandInput.value);
  });

  els.storyLog.addEventListener("click", (e) => {
    const chip = e.target.closest(".chip-btn");
    if (chip) {
      sendCommand(chip.dataset.cmd);
    }
  });

  els.btnNew.addEventListener("click", startNewGame);
  els.btnGameoverNew.addEventListener("click", startNewGame);

  els.btnDebug.addEventListener("click", () => {
    const isHidden = els.debugPanel.classList.toggle("hidden");
    els.workspace.classList.toggle("with-debug", !isHidden);
    els.btnDebug.setAttribute("aria-expanded", String(!isHidden));
  });

  els.btnClearDebug.addEventListener("click", () => {
    els.debugList.innerHTML = `<p class="muted">Cleared view (logs remain in logs/turns.jsonl).</p>`;
  });

  els.btnSave.addEventListener("click", () => {
    els.saveSlotInput.value = sessionId || "save_1";
    els.saveFeedback.classList.add("hidden");
    els.saveModal.classList.remove("hidden");
    els.saveSlotInput.focus();
  });

  els.saveForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    const saveId = els.saveSlotInput.value.trim();
    const res = await fetch("/api/save", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ session_id: sessionId, save_id: saveId }),
    });
    if (res.ok) {
      els.saveFeedback.textContent = `Saved as "${saveId}".`;
      els.saveFeedback.classList.remove("hidden");
    } else {
      els.saveFeedback.textContent = "Invalid save name. Use letters, numbers, '_' or '-'.";
      els.saveFeedback.classList.remove("hidden");
    }
  });

  els.btnLoad.addEventListener("click", async () => {
    els.loadModal.classList.remove("hidden");
    els.loadList.innerHTML = `<p class="muted">Loading saved games…</p>`;
    const res = await fetch("/api/sessions");
    if (!res.ok) {
      els.loadList.innerHTML = `<p class="muted">Could not fetch saved games.</p>`;
      return;
    }
    const data = await res.json();
    const sessions = (data.sessions || []).filter((s) => !s.session_id.startsWith("eval_"));
    if (sessions.length === 0) {
      els.loadList.innerHTML = `<p class="muted">No saved sessions found.</p>`;
      return;
    }
    els.loadList.innerHTML = "";
    sessions.forEach((s) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "load-item";
      btn.innerHTML = `
        <span><strong>${escapeHtml(s.session_id)}</strong> · ${escapeHtml(s.room_name)}</span>
        <span class="muted">HP ${s.health}/10 · ${s.coins}c · ${escapeHtml(s.status)}</span>
      `;
      btn.addEventListener("click", async () => {
        sessionId = s.session_id;
        localStorage.setItem(SESSION_KEY, sessionId);
        els.loadModal.classList.add("hidden");
        const detail = await refreshSessionView();
        await refreshDebugLogs();
        if (detail) {
          els.storyLog.innerHTML = "";
          appendEntry(
            "entry-intro",
            `<h2>Loaded Session: ${escapeHtml(detail.session_id)}</h2>
             <p>You are in the <strong>${escapeHtml(detail.room_name)}</strong>. ${escapeHtml(detail.room_description)}</p>`
          );
        }
        els.commandInput.focus();
      });
      els.loadList.appendChild(btn);
    });
  });

  document.querySelectorAll("[data-close-modal]").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.getElementById(btn.dataset.closeModal).classList.add("hidden");
      els.commandInput.focus();
    });
  });

  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") {
      els.saveModal.classList.add("hidden");
      els.loadModal.classList.add("hidden");
      els.commandInput.focus();
    }
  });

  // Boot: resume existing session or start fresh
  async function init() {
    const saved = localStorage.getItem(SESSION_KEY);
    if (saved) {
      sessionId = saved;
      const detail = await refreshSessionView();
      if (detail) {
        renderIntro(detail);
        await refreshDebugLogs();
        els.commandInput.focus();
        return;
      }
    }
    await startNewGame();
  }

  init();
})();
