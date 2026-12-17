(() => {
  "use strict";

  // Optional, browser-only voice layer. It never calls the application API.
  if (!("speechSynthesis" in window) || !("SpeechSynthesisUtterance" in window)) return;

  const targets = ["report", "poetResult", "dictionaryResult", "grammarResult"]
    .map(id => document.getElementById(id))
    .filter(Boolean);
  if (!targets.length) return;

  let activeButton = null;
  let chunks = [];
  let chunkIndex = 0;
  let activeUtterance = null;
  let voices = [];

  const style = document.createElement("style");
  style.textContent = `
    .voice-reader-controls{display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin:0 0 14px}
    .voice-reader-button{font:600 13px 'IBM Plex Sans Arabic',sans-serif;padding:8px 14px;border:1px solid #d6ad61;border-radius:10px;background:linear-gradient(180deg,#126a63,#06413f);color:#f6dfaa;cursor:pointer}
    .voice-reader-button:disabled{opacity:.55;cursor:not-allowed}
    .voice-reader-note{font:12px 'IBM Plex Sans Arabic',sans-serif;color:#d7c9a9}
    .portrait-frame.voice-speaking{animation:voicePortraitPulse 1.35s ease-in-out infinite;box-shadow:0 0 0 5px #0b4c49,0 0 0 8px #d7aa59,0 0 0 14px #e7bd6840,0 12px 28px #001918aa,inset 0 2px 4px #fff}
    @keyframes voicePortraitPulse{0%,100%{filter:brightness(1)}50%{filter:brightness(1.13)}}
    @media(prefers-reduced-motion:reduce){.portrait-frame.voice-speaking{animation:none;outline:3px solid #e7bd68}}
  `;
  document.head.append(style);

  function loadVoices() {
    voices = window.speechSynthesis.getVoices() || [];
  }
  loadVoices();
  window.speechSynthesis.addEventListener?.("voiceschanged", loadVoices);

  function chooseArabicVoice() {
    loadVoices();
    return voices.find(v => /^ar[-_](SA|EG|AE|JO|KW|MA|DZ)/i.test(v.lang))
      || voices.find(v => /^ar/i.test(v.lang))
      || null;
  }

  function splitForSpeech(text) {
    const clean = String(text || "").replace(/\\s+/g, " ").trim();
    if (!clean) return [];
    const sentences = clean.match(/[^.!؟؛。]+[.!؟؛。]?/gu) || [clean];
    const result = [];
    for (const sentence of sentences) {
      const words = sentence.trim().split(/\\s+/);
      let part = "";
      for (const word of words) {
        const candidate = part ? part + " " + word : word;
        if (candidate.length > 190 && part) {
          result.push(part);
          part = word;
        } else {
          part = candidate;
        }
      }
      if (part) result.push(part);
    }
    return result;
  }

  function setPortraitSpeaking(speaking) {
    document.querySelector(".portrait-frame")?.classList.toggle("voice-speaking", speaking);
  }

  function resetControls() {
    targets.forEach(target => {
      const button = target.querySelector(".voice-reader-button");
      if (button) {
        button.textContent = "استمع إلى النتيجة";
        button.setAttribute("aria-pressed", "false");
      }
    });
    activeButton = null;
    activeUtterance = null;
    chunks = [];
    chunkIndex = 0;
    setPortraitSpeaking(false);
  }

  function stopReading() {
    window.speechSynthesis.cancel();
    resetControls();
  }

  function speakNext() {
    if (chunkIndex >= chunks.length) {
      resetControls();
      return;
    }
    const utterance = new SpeechSynthesisUtterance(chunks[chunkIndex]);
    utterance.lang = "ar-SA";
    utterance.rate = 0.92;
    utterance.pitch = 1;
    utterance.volume = 1;
    const voice = chooseArabicVoice();
    if (voice) {
      utterance.voice = voice;
      utterance.lang = voice.lang;
    }
    activeUtterance = utterance;
    utterance.onend = () => {
      if (activeUtterance !== utterance) return;
      chunkIndex += 1;
      speakNext();
    };
    utterance.onerror = () => {
      if (activeUtterance !== utterance) return;
      resetControls();
    };
    window.speechSynthesis.speak(utterance);
  }

  function startReading(target, button) {
    const copy = target.cloneNode(true);
    copy.querySelectorAll(".voice-reader-controls,button,script,style,[aria-hidden='true']").forEach(el => el.remove());
    const text = copy.innerText || copy.textContent || "";
    chunks = splitForSpeech(text);
    if (!chunks.length) {
      button.textContent = "لا يوجد نص لقراءته";
      return;
    }
    window.speechSynthesis.cancel();
    resetControls();
    chunks = splitForSpeech(text);
    chunkIndex = 0;
    activeButton = button;
    button.textContent = "إيقاف القراءة";
    button.setAttribute("aria-pressed", "true");
    setPortraitSpeaking(true);
    speakNext();
  }

  function addControl(target) {
    if (!target || target.querySelector(":scope > .voice-reader-controls")) return;
    if (target.classList.contains("hidden") || !String(target.innerText || target.textContent || "").trim()) return;
    const bar = document.createElement("div");
    bar.className = "voice-reader-controls";
    const button = document.createElement("button");
    button.type = "button";
    button.className = "voice-reader-button";
    button.textContent = "استمع إلى النتيجة";
    button.setAttribute("aria-pressed", "false");
    button.addEventListener("click", () => {
      if (activeButton === button) {
        stopReading();
      } else {
        startReading(target, button);
      }
    });
    bar.append(button);
    target.prepend(bar);
  }

  targets.forEach(target => {
    addControl(target);
    const observer = new MutationObserver(() => addControl(target));
    observer.observe(target, {childList:true, subtree:false, attributes:true, attributeFilter:["class"]});
  });

  document.addEventListener("visibilitychange", () => {
    if (document.hidden && activeButton) stopReading();
  });
})();