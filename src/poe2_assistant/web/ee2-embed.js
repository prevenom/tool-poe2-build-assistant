// Runs in Exiled Exchange 2's page when it is shown inside this tool (added by the relay in exchange.py).
(() => {
  // The program sends hotkeys and items to the page that connected last. This copy must not take them away from
  // the overlay in the game, nor write settings: it gets a connection that opens and stays silent.
  const Real = window.WebSocket;
  class Silent extends EventTarget {
    constructor() { super(); this.readyState = 0; setTimeout(() => { this.readyState = 1; this.onopen?.({}); }, 0); }
    send() {}
    close() { this.readyState = 3; }
  }
  window.WebSocket = new Proxy(Real, {
    construct: (T, args) => (String(args[0]).endsWith("/events") ? new Silent() : new T(...args)),
  });

  // It reads modifiers only from the detailed item text (Ctrl+Alt+C), where a line such as { Prefix Modifier ... }
  // stands before each. For the plain text (Ctrl+C, trade site) those lines are added, without name and tier.
  function detailed(text) {
    if (/^\{.*\}\s*$/m.test(text) || !/^Rarity: (Magic|Rare|Unique)\s*$/m.test(text)) return text;
    const unique = /^Rarity: Unique/m.test(text), parts = text.replace(/\r/g, "").split(/\n-{4,}\n/);
    const from = parts.findIndex((p) => /^Item Level: /m.test(p));
    if (from < 0) return text;
    let explicit = 0;
    return parts.map((p, i) => {
      const lines = p.split("\n").filter((l) => l.trim());
      if (i <= from || !lines.length || /^(Corrupted|Twice Corrupted|Mirrored|Sanctified|Split|Unidentified|Note: |Requires|Requirements|Sockets|Grants Skill)/.test(lines[0])
        || lines.every((l) => /\((added )?rune\)$|\(enchant\)$/.test(l))) return p;
      if (lines.every((l) => l.endsWith("(implicit)"))) return lines.map((l) => `{ Implicit Modifier }\n${l}`).join("\n");
      if (unique && explicit++) return p;                    // flavour text after a unique's modifiers
      return lines.map((l) => `{ ${unique ? "Unique" : "Prefix"} Modifier }\n${l}`).join("\n");
    }).join("\n--------\n");
  }

  // The tool hands over an item text; it goes into the page's own "Price check (Ctrl + V)" field
  let waiting = null;
  const field = () => document.querySelector("#overlay-window textarea");
  function check() {
    const f = field();
    if (!f || waiting == null) return;
    f.value = detailed(waiting); waiting = null;
    f.dispatchEvent(new Event("input", { bubbles: true }));
  }
  window.addEventListener("message", (e) => {
    const from = new URL(e.origin);
    if (e.source !== window.parent || !["127.0.0.1", "localhost"].includes(from.hostname)) return;
    if (typeof e.data?.ee2Item === "string") { waiting = e.data.ee2Item; check(); }
  });
  const timer = setInterval(() => {
    if (!field()) return;
    clearInterval(timer);
    check();
    window.parent.postMessage({ ee2Ready: true }, "*");
  }, 100);
})();
