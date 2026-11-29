/* ToolUp Vanilla ES6 Progressive Interactions (Live Directory, Live Slot Picker, Star Picker, Upload Dropzone) */
(function () {
  "use strict";

  const debounce = (fn, delayMs) => {
    let timer = null;
    return (...args) => {
      window.clearTimeout(timer);
      timer = window.setTimeout(() => fn(...args), delayMs);
    };
  };

  /* 1. Live Directory Search & Filtering (Zero-Reload Partial Swap) */
  function initLiveDirectory() {
    const form = document.querySelector("[data-live-directory-form]");
    const container = document.getElementById("directory-results-container");
    if (!form || !container) return;

    const searchInput = form.querySelector("input[name='q']");
    const barangaySelect = form.querySelector("select[name='barangay']");
    const categoryInput = form.querySelector("input[name='category']");
    const categoryPills = form.querySelectorAll("[data-category-pill]");
    let activeController = null;

    async function fetchDirectory() {
      if (activeController) activeController.abort();
      activeController = new AbortController();

      const params = new URLSearchParams(new FormData(form));
      for (const [key, val] of [...params.entries()]) {
        if (!val.trim()) params.delete(key);
      }

      const browserUrl = params.toString()
        ? `${form.action}?${params.toString()}`
        : form.action;
      window.history.replaceState({}, "", browserUrl);

      params.set("partial", "1");
      container.classList.add("tu-loading");

      try {
        const resp = await fetch(`${form.action}?${params.toString()}`, {
          headers: { "X-Requested-With": "XMLHttpRequest" },
          signal: activeController.signal,
        });
        if (resp.ok) {
          container.innerHTML = await resp.text();
        }
      } catch (err) {
        if (err.name !== "AbortError") {
          form.submit();
        }
      } finally {
        container.classList.remove("tu-loading");
      }
    }

    const debouncedFetch = debounce(fetchDirectory, 250);

    form.addEventListener("submit", (e) => {
      e.preventDefault();
      fetchDirectory();
    });

    if (searchInput) {
      searchInput.addEventListener("input", debouncedFetch);
    }
    if (barangaySelect) {
      barangaySelect.addEventListener("change", fetchDirectory);
    }

    categoryPills.forEach((pill) => {
      pill.addEventListener("click", (e) => {
        e.preventDefault();
        const slug = pill.dataset.categoryPill || "";
        if (categoryInput) categoryInput.value = slug;
        categoryPills.forEach((p) => p.classList.toggle("active", p === pill));
        fetchDirectory();
      });
    });
  }

  /* 2. Live Booking Date -> Time-Slot Availability Picker */
  function initLiveSlotPicker() {
    const dateInput = document.querySelector("[data-live-slot-date]");
    const slotContainer = document.getElementById("slot-picker-container");
    if (!dateInput || !slotContainer) return;

    const endpoint = dateInput.dataset.slotUrl;
    if (!endpoint) return;

    dateInput.addEventListener("change", async () => {
      const selectedDate = dateInput.value;
      if (!selectedDate) return;

      slotContainer.classList.add("tu-loading");
      try {
        const url = `${endpoint}?date=${encodeURIComponent(selectedDate)}&partial=slots`;
        const resp = await fetch(url, {
          headers: { "X-Requested-With": "XMLHttpRequest" },
        });
        if (resp.ok) {
          slotContainer.innerHTML = await resp.text();
        }
      } finally {
        slotContainer.classList.remove("tu-loading");
      }
    });
  }

  /* 3. Interactive 1-5 Star Rating Picker */
  function initStarPicker() {
    const picker = document.querySelector("[data-star-picker]");
    if (!picker) return;

    const hiddenInput = picker.querySelector("input[name='rating']");
    const labelEl = picker.querySelector("[data-star-label]");
    const buttons = Array.from(picker.querySelectorAll("[data-star-value]"));
    const labels = {
      1: "1 / 5 — Poor",
      2: "2 / 5 — Fair",
      3: "3 / 5 — Good",
      4: "4 / 5 — Very Good",
      5: "5 / 5 — Excellent",
    };

    let selected = parseInt(hiddenInput?.value || "5", 10);

    function render(value) {
      buttons.forEach((btn) => {
        const val = parseInt(btn.dataset.starValue, 10);
        btn.classList.toggle("is-active", val <= value);
      });
      if (labelEl) {
        labelEl.textContent = labels[value] || "";
      }
    }

    buttons.forEach((btn) => {
      const val = parseInt(btn.dataset.starValue, 10);
      btn.addEventListener("mouseenter", () => render(val));
      btn.addEventListener("click", () => {
        selected = val;
        if (hiddenInput) hiddenInput.value = String(val);
        render(selected);
      });
    });

    picker.addEventListener("mouseleave", () => render(selected));
    render(selected);
  }

  /* 4. Verification Upload Dropzone Preview */
  function initUploadDropzone() {
    const zone = document.querySelector("[data-upload-dropzone]");
    if (!zone) return;

    const fileInput = zone.querySelector("input[type='file']");
    const preview = zone.querySelector("[data-file-preview]");
    if (!fileInput || !preview) return;

    function updatePreview(files) {
      if (!files || !files.length) {
        preview.textContent = "PDF, JPG, or PNG up to 5 MB";
        return;
      }
      const file = files[0];
      const sizeKb = Math.max(1, Math.round(file.size / 1024));
      preview.textContent = `Selected: ${file.name} (${sizeKb} KB)`;
    }

    zone.addEventListener("click", (e) => {
      if (e.target !== fileInput) fileInput.click();
    });

    fileInput.addEventListener("change", () => updatePreview(fileInput.files));

    ["dragenter", "dragover"].forEach((evt) => {
      zone.addEventListener(evt, (e) => {
        e.preventDefault();
        zone.classList.add("is-dragover");
      });
    });

    ["dragleave", "drop"].forEach((evt) => {
      zone.addEventListener(evt, (e) => {
        e.preventDefault();
        zone.classList.remove("is-dragover");
      });
    });

    zone.addEventListener("drop", (e) => {
      if (e.dataTransfer?.files?.length) {
        fileInput.files = e.dataTransfer.files;
        updatePreview(fileInput.files);
      }
    });
  }

  /* 5. Prevent Accidental Double-Submit with Loading Label */
  function initSubmitGuards() {
    document.querySelectorAll("form[data-submit-guard]").forEach((form) => {
      form.addEventListener("submit", () => {
        const btn = form.querySelector("button[type='submit']");
        if (btn && !btn.disabled) {
          btn.disabled = true;
          const loadingText = btn.dataset.loadingText || "Processing...";
          btn.innerHTML = `<span class="spinner-border spinner-border-sm me-2" role="status" aria-hidden="true"></span>${loadingText}`;
        }
      });
    });
  }

  /* 6. Lightweight Confirmation Prompts for Destructive Actions */
  function initConfirmActions() {
    document.querySelectorAll("form[data-confirm]").forEach((form) => {
      form.addEventListener("submit", (e) => {
        const msg = form.dataset.confirm || "Are you sure you want to continue?";
        if (!window.confirm(msg)) {
          e.preventDefault();
        }
      });
    });
  }

  /* 7. Password Show/Hide Eye Toggle on Auth Forms */
  function initPasswordToggles() {
    document.querySelectorAll("input[type='password']").forEach((input) => {
      if (input.dataset.toggleBound) return;
      input.dataset.toggleBound = "1";

      const wrapper = document.createElement("div");
      wrapper.className = "input-group";
      input.parentNode.insertBefore(wrapper, input);
      wrapper.appendChild(input);

      const toggleBtn = document.createElement("button");
      toggleBtn.type = "button";
      toggleBtn.className = "btn tu-btn-ghost border-start-0";
      toggleBtn.setAttribute("aria-label", "Toggle password visibility");
      toggleBtn.innerHTML = '<i class="bi bi-eye"></i>';
      toggleBtn.addEventListener("click", () => {
        const isHidden = input.type === "password";
        input.type = isHidden ? "text" : "password";
        toggleBtn.innerHTML = isHidden ? '<i class="bi bi-eye-slash"></i>' : '<i class="bi bi-eye"></i>';
      });
      wrapper.appendChild(toggleBtn);
    });
  }

  document.addEventListener("DOMContentLoaded", () => {
    initLiveDirectory();
    initLiveSlotPicker();
    initStarPicker();
    initUploadDropzone();
    initSubmitGuards();
    initConfirmActions();
    initPasswordToggles();
  });
})();
