/* ToolUp Interactive 75|25 Cebu City Map Controller (Google Maps API + Real Building-Footprint Slippy Engine) */
(function () {
  "use strict";

  const appEl = document.getElementById("cebu-map-app");
  if (!appEl) return;

  const ROLE_MODE = appEl.dataset.roleMode || "guest";
  const JOBS_API_URL = appEl.dataset.jobsApiUrl || "/map/api/jobs/";
  const GOOGLE_MAPS_KEY = (appEl.dataset.googleMapsKey || "").trim();
  const CENTER_LAT = parseFloat(appEl.dataset.centerLat || "10.3268");
  const CENTER_LNG = parseFloat(appEl.dataset.centerLng || "123.9025");

  const initialJobsEl = document.getElementById("tu-initial-jobs");
  const barangayCoordsEl = document.getElementById("tu-barangay-coords");
  const BARANGAY_COORDS = barangayCoordsEl ? JSON.parse(barangayCoordsEl.textContent) : {};

  const TILE_SIZE = 256;
  const MIN_ZOOM = 11;
  const MAX_ZOOM = 19;
  const DEFAULT_ZOOM = 15; // Shows real Cebu City building footprint blocks right away

  const state = {
    jobs: initialJobsEl ? JSON.parse(initialJobsEl.textContent) : [],
    selectedJobId: null,
    draftPin: null, // { lat, lng, barangay }
    engine: null, // "google" | "slippy"
    styleMode: "clean", // "clean" | "gta"
    gmap: null,
    gmarkers: new Map(),
    gdraftMarker: null,
    slippy: {
      lat: CENTER_LAT,
      lng: CENTER_LNG,
      zoom: DEFAULT_ZOOM,
      isDragging: false,
      dragMoved: false,
      startX: 0,
      startY: 0,
      startWorldX: 0,
      startWorldY: 0,
      lastWheelTs: 0,
      pruneTimer: null,
      tilesLayer: null,
      pinsLayer: null,
      tileCache: new Map(),
    },
  };

  function getCsrfToken() {
    const input = document.querySelector("input[name='csrfmiddlewaretoken']");
    if (input) return input.value;
    const match = document.cookie.match(/(?:^|;\s*)csrftoken=([^;]+)/);
    return match ? decodeURIComponent(match[1]) : "";
  }

  function escapeHtml(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function showToast(message, isError = false) {
    const toast = document.getElementById("tu-map-toast");
    if (!toast) return;
    toast.textContent = message;
    toast.className = `tu-map-toast ${isError ? "is-error" : "is-success"}`;
    window.clearTimeout(toast._timer);
    toast._timer = window.setTimeout(() => {
      toast.classList.add("d-none");
    }, 3600);
  }

  function findNearestBarangay(lat, lng) {
    let bestName = "Lahug";
    let bestDist = Infinity;
    for (const [name, pt] of Object.entries(BARANGAY_COORDS)) {
      const d = Math.hypot(pt.lat - lat, pt.lng - lng);
      if (d < bestDist) {
        bestDist = d;
        bestName = name;
      }
    }
    return bestName;
  }

  function setModalCoords(lat, lng, snapBarangay = false) {
    const latInput = document.getElementById("job_latitude");
    const lngInput = document.getElementById("job_longitude");
    const display = document.getElementById("job_coords_display");
    const brgySelect = document.getElementById("job_barangay");
    if (latInput) latInput.value = lat.toFixed(6);
    if (lngInput) lngInput.value = lng.toFixed(6);
    if (display) display.textContent = `${lat.toFixed(4)}, ${lng.toFixed(4)}`;
    if (snapBarangay && brgySelect) {
      const nearest = findNearestBarangay(lat, lng);
      if ([...brgySelect.options].some((o) => o.value === nearest)) {
        brgySelect.value = nearest;
      }
    }
  }

  function openClientPinModal(lat, lng) {
    if (ROLE_MODE !== "client") return;
    setModalCoords(lat, lng, true);
    const modalEl = document.getElementById("postJobModal");
    if (modalEl && window.bootstrap) {
      window.bootstrap.Modal.getOrCreateInstance(modalEl).show();
    }
  }

  function setDraftPin(lat, lng) {
    if (ROLE_MODE !== "client") return;
    const barangay = findNearestBarangay(lat, lng);
    state.draftPin = { lat, lng, barangay };
    setModalCoords(lat, lng, true);
    renderDraftConfirmBar();
    renderPins();
  }

  function clearDraftPin() {
    state.draftPin = null;
    if (state.gdraftMarker) {
      state.gdraftMarker.setMap(null);
      state.gdraftMarker = null;
    }
    renderDraftConfirmBar();
    renderPins();
  }

  function renderDraftConfirmBar() {
    const bar = document.getElementById("tu-pin-confirm-bar");
    if (!bar) return;
    if (!state.draftPin) {
      bar.classList.add("d-none");
      bar.innerHTML = "";
      return;
    }
    const { lat, lng, barangay } = state.draftPin;
    bar.innerHTML = `
      <div class="d-flex align-items-center gap-2">
        <span class="tu-icon-box tu-icon-yellow" style="width: 30px; height: 30px; font-size: 0.85rem;">
          <i class="bi bi-geo-alt-fill"></i>
        </span>
        <div>
          <div class="fw-semibold small text-dark">Pin dropped near Brgy. ${escapeHtml(barangay)}</div>
          <div class="text-muted" style="font-size: 0.72rem;">${lat.toFixed(5)}, ${lng.toFixed(5)}</div>
        </div>
      </div>
      <div class="d-flex align-items-center gap-2">
        <button type="button" class="btn btn-warning btn-sm rounded-pill px-3" id="tu-confirm-draft-pin">
          <i class="bi bi-plus-lg me-1"></i>Post Job Here
        </button>
        <button type="button" class="btn tu-btn-ghost btn-sm rounded-pill" id="tu-cancel-draft-pin">
          Cancel
        </button>
      </div>
    `;
    bar.classList.remove("d-none");
    bar.querySelector("#tu-confirm-draft-pin")?.addEventListener("click", () => {
      if (state.draftPin) openClientPinModal(state.draftPin.lat, state.draftPin.lng);
    });
    bar.querySelector("#tu-cancel-draft-pin")?.addEventListener("click", clearDraftPin);
  }

  /* =========================================================================
     Web Mercator Projection Helpers & Overlapping-Pin Offset
     ========================================================================= */
  function latLngToWorld(lat, lng, zoom) {
    const scale = TILE_SIZE * Math.pow(2, zoom);
    const x = ((lng + 180) / 360) * scale;
    const sinLat = Math.sin((lat * Math.PI) / 180);
    const y = (0.5 - Math.log((1 + sinLat) / (1 - sinLat)) / (4 * Math.PI)) * scale;
    return { x, y };
  }

  function worldToLatLng(x, y, zoom) {
    const scale = TILE_SIZE * Math.pow(2, zoom);
    const lng = (x / scale) * 360 - 180;
    const n = Math.PI - (2 * Math.PI * y) / scale;
    const lat = (180 / Math.PI) * Math.atan(0.5 * (Math.exp(n) - Math.exp(-n)));
    return { lat, lng };
  }

  function computePinDisplayCoords(jobs) {
    // Gently spiral-offset pins sharing identical coordinates so none hide underneath another
    const bucketCounts = new Map();
    return jobs.map((job) => {
      const key = `${job.latitude.toFixed(4)},${job.longitude.toFixed(4)}`;
      const idx = bucketCounts.get(key) || 0;
      bucketCounts.set(key, idx + 1);
      if (idx === 0) return { job, lat: job.latitude, lng: job.longitude };
      const angle = idx * 2.1;
      const radius = 0.00045 * Math.ceil(idx / 3);
      return {
        job,
        lat: job.latitude + Math.cos(angle) * radius,
        lng: job.longitude + Math.sin(angle) * radius,
      };
    });
  }

  /* =========================================================================
     Real Building-Footprint Slippy Map Engine (OSM Standard + Tile Buffering)
     ========================================================================= */
  function pruneStaleTiles(activeZoom, activeKeys) {
    const { tileCache } = state.slippy;
    for (const [key, entry] of tileCache.entries()) {
      if (entry.zoom !== activeZoom || !activeKeys.has(key)) {
        entry.img.remove();
        tileCache.delete(key);
      }
    }
  }

  function renderSlippyView() {
    const canvas = document.getElementById("tu-map-canvas");
    const { tilesLayer, pinsLayer, lat, lng, zoom, tileCache } = state.slippy;
    if (!canvas || !tilesLayer || !pinsLayer) return;

    const width = canvas.clientWidth || 960;
    const height = canvas.clientHeight || 640;
    const centerWorld = latLngToWorld(lat, lng, zoom);
    const topLeftX = centerWorld.x - width / 2;
    const topLeftY = centerWorld.y - height / 2;

    const minTileX = Math.floor(topLeftX / TILE_SIZE) - 1;
    const maxTileX = Math.floor((topLeftX + width) / TILE_SIZE) + 1;
    const minTileY = Math.floor(topLeftY / TILE_SIZE) - 1;
    const maxTileY = Math.floor((topLeftY + height) / TILE_SIZE) + 1;
    const maxIndex = Math.pow(2, zoom);
    const mode = state.styleMode;

    const activeKeys = new Set();
    let pendingLoads = 0;

    // Reposition any buffered previous-zoom tiles scaled underneath so there is zero gray flash
    for (const entry of tileCache.values()) {
      if (entry.zoom !== zoom || entry.mode !== mode) {
        const scaleFactor = Math.pow(2, zoom - entry.zoom);
        const scaledSize = TILE_SIZE * scaleFactor;
        const px = entry.tx * scaledSize - topLeftX;
        const py = entry.ty * scaledSize - topLeftY;
        entry.img.style.zIndex = "1";
        entry.img.style.width = `${scaledSize}px`;
        entry.img.style.height = `${scaledSize}px`;
        entry.img.style.transform = `translate3d(${Math.round(px)}px, ${Math.round(py)}px, 0)`;
      }
    }

    for (let tx = minTileX; tx <= maxTileX; tx++) {
      for (let ty = minTileY; ty <= maxTileY; ty++) {
        if (ty < 0 || ty >= maxIndex) continue;
        const wrappedX = ((tx % maxIndex) + maxIndex) % maxIndex;
        const key = `${mode}/${zoom}/${wrappedX}/${ty}`;
        activeKeys.add(key);

        let entry = tileCache.get(key);
        if (!entry) {
          const img = document.createElement("img");
          const primaryUrl =
            mode === "gta"
              ? `https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Light_Gray_Base/MapServer/tile/${zoom}/${ty}/${wrappedX}`
              : `https://server.arcgisonline.com/ArcGIS/rest/services/World_Street_Map/MapServer/tile/${zoom}/${ty}/${wrappedX}`;
          const fallbackUrl = `https://server.arcgisonline.com/ArcGIS/rest/services/World_Topo_Map/MapServer/tile/${zoom}/${ty}/${wrappedX}`;

          img.alt = "";
          img.draggable = false;
          img.className = "tu-slippy-tile";
          img.style.zIndex = "2";
          entry = { img, zoom, mode, tx, ty, loaded: false };
          pendingLoads += 1;
          img.addEventListener("load", () => {
            entry.loaded = true;
            img.classList.add("is-loaded");
          });
          img.addEventListener("error", () => {
            if (!img.dataset.fallbackTried) {
              img.dataset.fallbackTried = "1";
              img.src = fallbackUrl;
            }
          });
          img.src = primaryUrl;
          if (img.complete && img.naturalWidth > 0) {
            entry.loaded = true;
            img.classList.add("is-loaded");
          }
          tileCache.set(key, entry);
          tilesLayer.appendChild(img);
        } else if (!entry.loaded) {
          pendingLoads += 1;
        }

        const px = Math.round(tx * TILE_SIZE - topLeftX);
        const py = Math.round(ty * TILE_SIZE - topLeftY);
        entry.img.style.zIndex = "2";
        entry.img.style.width = `${TILE_SIZE}px`;
        entry.img.style.height = `${TILE_SIZE}px`;
        entry.img.style.transform = `translate3d(${px}px, ${py}px, 0)`;
      }
    }

    window.clearTimeout(state.slippy.pruneTimer);
    if (pendingLoads === 0) {
      pruneStaleTiles(zoom, activeKeys);
    } else {
      state.slippy.pruneTimer = window.setTimeout(() => pruneStaleTiles(zoom, activeKeys), 480);
    }

    // Position Google-style Red Teardrop Pins + optional Client draft pin
    const positioned = computePinDisplayCoords(state.jobs);
    const jobPinsHtml = positioned
      .map(({ job, lat: pLat, lng: pLng }) => {
        const pt = latLngToWorld(pLat, pLng, zoom);
        const left = pt.x - topLeftX;
        const top = pt.y - topLeftY;
        const isSelected = job.id === state.selectedJobId;
        const lockedClass = job.is_locked ? "is-locked" : "";
        const selectedClass = isSelected ? "is-selected" : "";
        const fill = job.is_locked ? "#64748b" : "#ea4335";
        const stroke = job.is_locked ? "#475569" : "#b91c1c";
        const dot = job.is_locked ? "#e2e8f0" : "#ffffff";

        return `
          <button
            type="button"
            class="tu-map-pin-btn ${lockedClass} ${selectedClass}"
            data-job-pin="${job.id}"
            style="transform: translate3d(${left.toFixed(1)}px, ${top.toFixed(1)}px, 0);"
            aria-label="${escapeHtml(job.title)} in Brgy. ${escapeHtml(job.barangay)}"
          >
            ${isSelected ? '<span class="tu-map-pin-pulse"></span>' : ""}
            <span class="tu-map-pin-shadow"></span>
            <svg class="tu-map-pin-svg" viewBox="0 0 32 42" width="32" height="42" aria-hidden="true">
              <path
                d="M16 1C8.3 1 2 7.3 2 15c0 10.2 12.6 24.4 13.1 25a1.2 1.2 0 0 0 1.8 0C17.4 39.4 30 25.2 30 15 30 7.3 23.7 1 16 1z"
                fill="${fill}"
                stroke="${stroke}"
                stroke-width="1.6"
              />
              <circle cx="16" cy="14.5" r="5.2" fill="${dot}"/>
            </svg>
            <span class="tu-map-pin-label">${escapeHtml(job.barangay)}</span>
          </button>
        `;
      })
      .join("");

    let draftPinHtml = "";
    if (state.draftPin) {
      const dpt = latLngToWorld(state.draftPin.lat, state.draftPin.lng, zoom);
      const dLeft = dpt.x - topLeftX;
      const dTop = dpt.y - topLeftY;
      draftPinHtml = `
        <div
          class="tu-map-pin-btn tu-map-pin-draft"
          style="transform: translate3d(${dLeft.toFixed(1)}px, ${dTop.toFixed(1)}px, 0);"
          aria-label="Draft job pin"
        >
          <span class="tu-map-pin-pulse"></span>
          <svg class="tu-map-pin-svg" viewBox="0 0 32 42" width="34" height="44" aria-hidden="true">
            <path
              d="M16 1C8.3 1 2 7.3 2 15c0 10.2 12.6 24.4 13.1 25a1.2 1.2 0 0 0 1.8 0C17.4 39.4 30 25.2 30 15 30 7.3 23.7 1 16 1z"
              fill="#facc15"
              stroke="#dc2626"
              stroke-width="2"
            />
            <circle cx="16" cy="14.5" r="5" fill="#dc2626"/>
          </svg>
          <span class="tu-map-pin-label">New Job Pin</span>
        </div>
      `;
    }

    pinsLayer.innerHTML = jobPinsHtml + draftPinHtml;

    pinsLayer.querySelectorAll("[data-job-pin]").forEach((btn) => {
      btn.addEventListener("click", (e) => {
        e.stopPropagation();
        selectJob(parseInt(btn.dataset.jobPin, 10));
      });
    });
  }

  function zoomSlippy(delta, anchorClientX = null, anchorClientY = null) {
    const nextZoom = Math.min(MAX_ZOOM, Math.max(MIN_ZOOM, state.slippy.zoom + delta));
    if (nextZoom === state.slippy.zoom) return;

    const canvas = document.getElementById("tu-map-canvas");
    if (canvas && anchorClientX !== null && anchorClientY !== null) {
      // Keep the exact Cebu City street/building under the mouse cursor fixed while zooming
      const rect = canvas.getBoundingClientRect();
      const offsetX = anchorClientX - rect.left - rect.width / 2;
      const offsetY = anchorClientY - rect.top - rect.height / 2;
      const centerWorld = latLngToWorld(state.slippy.lat, state.slippy.lng, state.slippy.zoom);
      const anchorLatLng = worldToLatLng(
        centerWorld.x + offsetX,
        centerWorld.y + offsetY,
        state.slippy.zoom
      );
      const anchorWorldNext = latLngToWorld(anchorLatLng.lat, anchorLatLng.lng, nextZoom);
      const nextCenter = worldToLatLng(
        anchorWorldNext.x - offsetX,
        anchorWorldNext.y - offsetY,
        nextZoom
      );
      state.slippy.lat = Math.min(10.45, Math.max(10.18, nextCenter.lat));
      state.slippy.lng = Math.min(124.05, Math.max(123.75, nextCenter.lng));
    }

    state.slippy.zoom = nextZoom;
    renderSlippyView();
  }

  function initSlippyTileMap() {
    state.engine = "slippy";
    const canvas = document.getElementById("tu-map-canvas");
    if (!canvas) return;

    canvas.innerHTML = `
      <div class="tu-slippy-stage" id="tu-slippy-stage">
        <div class="tu-slippy-tiles is-clean-google" id="tu-slippy-tiles"></div>
        <div class="tu-slippy-pins" id="tu-slippy-pins"></div>
      </div>
    `;

    const stage = document.getElementById("tu-slippy-stage");
    state.slippy.tilesLayer = document.getElementById("tu-slippy-tiles");
    state.slippy.pinsLayer = document.getElementById("tu-slippy-pins");

    const beginDrag = (clientX, clientY) => {
      state.slippy.isDragging = true;
      state.slippy.dragMoved = false;
      state.slippy.startX = clientX;
      state.slippy.startY = clientY;
      const cw = latLngToWorld(state.slippy.lat, state.slippy.lng, state.slippy.zoom);
      state.slippy.startWorldX = cw.x;
      state.slippy.startWorldY = cw.y;
      stage.classList.add("is-dragging");
    };

    const moveDrag = (clientX, clientY) => {
      if (!state.slippy.isDragging) return;
      const dx = clientX - state.slippy.startX;
      const dy = clientY - state.slippy.startY;
      if (Math.hypot(dx, dy) > 5) state.slippy.dragMoved = true;
      const next = worldToLatLng(
        state.slippy.startWorldX - dx,
        state.slippy.startWorldY - dy,
        state.slippy.zoom
      );
      state.slippy.lat = Math.min(10.45, Math.max(10.18, next.lat));
      state.slippy.lng = Math.min(124.05, Math.max(123.75, next.lng));
      renderSlippyView();
    };

    const endDrag = () => {
      if (!state.slippy.isDragging) return;
      state.slippy.isDragging = false;
      stage.classList.remove("is-dragging");
    };

    // Mouse drag
    stage.addEventListener("mousedown", (e) => {
      if (e.button !== 0 || e.target.closest("[data-job-pin]")) return;
      beginDrag(e.clientX, e.clientY);
    });
    window.addEventListener("mousemove", (e) => moveDrag(e.clientX, e.clientY));
    window.addEventListener("mouseup", endDrag);

    // Touch drag for mobile
    stage.addEventListener(
      "touchstart",
      (e) => {
        if (e.touches.length !== 1 || e.target.closest("[data-job-pin]")) return;
        beginDrag(e.touches[0].clientX, e.touches[0].clientY);
      },
      { passive: true }
    );
    stage.addEventListener(
      "touchmove",
      (e) => {
        if (e.touches.length !== 1) return;
        moveDrag(e.touches[0].clientX, e.touches[0].clientY);
      },
      { passive: true }
    );
    stage.addEventListener("touchend", endDrag);

    // Click to drop a visible draft pin for Clients
    stage.addEventListener("click", (e) => {
      if (state.slippy.dragMoved) {
        state.slippy.dragMoved = false;
        return;
      }
      if (e.target.closest("[data-job-pin]")) return;
      if (ROLE_MODE !== "client") return;

      const rect = canvas.getBoundingClientRect();
      const clickX = e.clientX - rect.left;
      const clickY = e.clientY - rect.top;
      const centerWorld = latLngToWorld(state.slippy.lat, state.slippy.lng, state.slippy.zoom);
      const worldX = centerWorld.x - rect.width / 2 + clickX;
      const worldY = centerWorld.y - rect.height / 2 + clickY;
      const { lat, lng } = worldToLatLng(worldX, worldY, state.slippy.zoom);
      setDraftPin(lat, lng);
    });

    stage.addEventListener("dblclick", (e) => {
      if (e.target.closest("[data-job-pin]")) return;
      zoomSlippy(1, e.clientX, e.clientY);
    });

    // Throttled, cursor-anchored wheel zoom so trackpads feel smooth like Google Maps
    stage.addEventListener(
      "wheel",
      (e) => {
        e.preventDefault();
        const now = Date.now();
        if (Math.abs(e.deltaY) < 6 || now - state.slippy.lastWheelTs < 180) return;
        state.slippy.lastWheelTs = now;
        zoomSlippy(e.deltaY < 0 ? 1 : -1, e.clientX, e.clientY);
      },
      { passive: false }
    );

    window.addEventListener("resize", renderSlippyView);
    if (window.ResizeObserver) {
      new window.ResizeObserver(() => renderSlippyView()).observe(canvas);
    }
    bindSharedMapButtons();
    renderSlippyView();
    window.requestAnimationFrame(renderSlippyView);
  }

  /* =========================================================================
     Google Maps JS API Renderer (When GOOGLE_MAPS_API_KEY is Set in .env)
     ========================================================================= */
  const GOOGLE_CLEAN_STYLES = [
    { featureType: "poi.business", stylers: [{ visibility: "off" }] },
    { featureType: "transit.station", stylers: [{ visibility: "simplified" }] },
    { featureType: "landscape.man_made", elementType: "geometry.fill", stylers: [{ color: "#ffffff" }] },
    { featureType: "landscape.man_made", elementType: "geometry.stroke", stylers: [{ color: "#cbd5e1" }] },
  ];

  const GOOGLE_GTA_STYLES = [
    { elementType: "geometry", stylers: [{ color: "#e5e7eb" }] },
    { elementType: "labels.icon", stylers: [{ visibility: "off" }] },
    { elementType: "labels.text.fill", stylers: [{ color: "#6b7280" }] },
    { elementType: "labels.text.stroke", stylers: [{ color: "#ffffff" }] },
    { featureType: "landscape.man_made", elementType: "geometry.fill", stylers: [{ color: "#ffffff" }] },
    { featureType: "landscape.man_made", elementType: "geometry.stroke", stylers: [{ color: "#cbd5e1" }] },
    { featureType: "poi", stylers: [{ visibility: "off" }] },
    { featureType: "road", elementType: "geometry", stylers: [{ color: "#f8fafc" }] },
    { featureType: "road.arterial", elementType: "geometry", stylers: [{ color: "#ffffff" }] },
    { featureType: "water", elementType: "geometry", stylers: [{ color: "#d6dbe3" }] },
  ];

  function initGoogleMap() {
    state.engine = "google";
    const canvas = document.getElementById("tu-map-canvas");
    if (!canvas || !window.google?.maps) {
      initSlippyTileMap();
      return;
    }

    const attr = document.getElementById("tu-map-attribution");
    if (attr) attr.classList.add("d-none");

    state.gmap = new window.google.maps.Map(canvas, {
      center: { lat: CENTER_LAT, lng: CENTER_LNG },
      zoom: DEFAULT_ZOOM,
      styles: GOOGLE_CLEAN_STYLES,
      disableDefaultUI: true,
      clickableIcons: false,
    });

    if (ROLE_MODE === "client") {
      state.gmap.addListener("click", (e) => {
        setDraftPin(e.latLng.lat(), e.latLng.lng());
      });
    }

    bindSharedMapButtons();
    renderPins();
  }

  function renderGooglePins() {
    if (!state.gmap || !window.google?.maps) return;
    state.gmarkers.forEach((m) => m.setMap(null));
    state.gmarkers.clear();

    computePinDisplayCoords(state.jobs).forEach(({ job, lat, lng }) => {
      const marker = new window.google.maps.Marker({
        position: { lat, lng },
        map: state.gmap,
        title: `${job.title} — Brgy. ${job.barangay}`,
        icon: {
          path: "M12 2C8.13 2 5 5.13 5 9c0 5.25 7 13 7 13s7-7.75 7-13c0-3.87-3.13-7-7-7z",
          fillColor: job.is_locked ? "#64748b" : "#ea4335",
          fillOpacity: 1,
          strokeColor: "#ffffff",
          strokeWeight: 2,
          scale: job.id === state.selectedJobId ? 1.9 : 1.55,
          anchor: new window.google.maps.Point(12, 22),
        },
      });
      marker.addListener("click", () => selectJob(job.id));
      state.gmarkers.set(job.id, marker);
    });

    if (state.gdraftMarker) {
      state.gdraftMarker.setMap(null);
      state.gdraftMarker = null;
    }
    if (state.draftPin) {
      state.gdraftMarker = new window.google.maps.Marker({
        position: { lat: state.draftPin.lat, lng: state.draftPin.lng },
        map: state.gmap,
        title: "New Job Pin",
        icon: {
          path: "M12 2C8.13 2 5 5.13 5 9c0 5.25 7 13 7 13s7-7.75 7-13c0-3.87-3.13-7-7-7z",
          fillColor: "#facc15",
          fillOpacity: 1,
          strokeColor: "#dc2626",
          strokeWeight: 2,
          scale: 1.8,
          anchor: new window.google.maps.Point(12, 22),
        },
      });
    }
  }

  function panToCoords(lat, lng, targetZoom = 16) {
    if (state.engine === "google" && state.gmap) {
      state.gmap.panTo({ lat, lng });
      if (state.gmap.getZoom() < targetZoom) state.gmap.setZoom(targetZoom);
    } else if (state.engine === "slippy") {
      state.slippy.lat = lat;
      state.slippy.lng = lng;
      state.slippy.zoom = Math.max(state.slippy.zoom, targetZoom);
      renderSlippyView();
    }
  }

  function bindSharedMapButtons() {
    document.getElementById("tu-zoom-in")?.addEventListener("click", () => {
      if (state.engine === "google" && state.gmap) {
        state.gmap.setZoom(state.gmap.getZoom() + 1);
      } else {
        zoomSlippy(1);
      }
    });

    document.getElementById("tu-zoom-out")?.addEventListener("click", () => {
      if (state.engine === "google" && state.gmap) {
        state.gmap.setZoom(state.gmap.getZoom() - 1);
      } else {
        zoomSlippy(-1);
      }
    });

    document.getElementById("tu-zoom-reset")?.addEventListener("click", () => {
      if (state.engine === "google" && state.gmap) {
        state.gmap.setCenter({ lat: CENTER_LAT, lng: CENTER_LNG });
        state.gmap.setZoom(DEFAULT_ZOOM);
      } else {
        state.slippy.lat = CENTER_LAT;
        state.slippy.lng = CENTER_LNG;
        state.slippy.zoom = DEFAULT_ZOOM;
        renderSlippyView();
      }
    });

    document.getElementById("tu-locate-me")?.addEventListener("click", () => {
      if (!navigator.geolocation) {
        showToast("Location services are unavailable in this browser.", true);
        return;
      }
      navigator.geolocation.getCurrentPosition(
        (pos) => {
          const { latitude, longitude } = pos.coords;
          const inCebu =
            latitude >= 10.18 && latitude <= 10.45 && longitude >= 123.75 && longitude <= 124.05;
          if (!inCebu) {
            showToast("Detected outside Cebu City — centered on Cebu City instead.");
            panToCoords(CENTER_LAT, CENTER_LNG, DEFAULT_ZOOM);
            return;
          }
          panToCoords(latitude, longitude, 16);
          if (ROLE_MODE === "client") setDraftPin(latitude, longitude);
          showToast("Centered on your current Cebu City location.");
        },
        () => {
          showToast("Location permission denied. Click any street on the map instead.", true);
        },
        { timeout: 6000 }
      );
    });

    const styleBtn = document.getElementById("tu-style-toggle");
    const styleLabel = document.getElementById("tu-style-toggle-label");
    styleBtn?.addEventListener("click", () => {
      state.styleMode = state.styleMode === "clean" ? "gta" : "clean";
      const isGta = state.styleMode === "gta";
      if (styleLabel) styleLabel.textContent = isGta ? "Clean Map" : "GTA6 Mono";
      styleBtn.classList.toggle("is-active", isGta);

      if (state.engine === "google" && state.gmap) {
        state.gmap.setOptions({ styles: isGta ? GOOGLE_GTA_STYLES : GOOGLE_CLEAN_STYLES });
      } else {
        state.slippy.tilesLayer?.classList.toggle("is-gta-mono", isGta);
        state.slippy.tilesLayer?.classList.toggle("is-clean-google", !isGta);
        renderSlippyView();
      }
    });
  }

  function renderPins() {
    if (state.engine === "google") {
      renderGooglePins();
    } else {
      renderSlippyView();
    }
  }

  /* =========================================================================
     25% Drawer List & Bottom-Left Job Detail Sheet Rendering
     ========================================================================= */
  function renderDrawerList() {
    const listEl = document.getElementById("tu-drawer-jobs-list");
    const countEl = document.getElementById("tu-drawer-count");
    const adminCountEl = document.getElementById("tu-admin-jobs-tab-count");
    if (!listEl) return;

    const count = state.jobs.length;
    if (countEl) countEl.textContent = `${count} location${count === 1 ? "" : "s"} pinned`;
    if (adminCountEl) adminCountEl.textContent = String(count);

    if (!count) {
      listEl.innerHTML = `
        <div class="p-4 text-center rounded-3 border" style="background: var(--tu-canvas);">
          <div class="tu-icon-box tu-icon-red mx-auto mb-2"><i class="bi bi-geo-alt"></i></div>
          <div class="fw-semibold small text-dark mb-1">No matching jobs on map</div>
          <div class="small text-muted">
            ${
              ROLE_MODE === "client"
                ? "Click any street or building on Cebu City to drop a pin and post work."
                : "Try clearing your search or barangay filter."
            }
          </div>
        </div>
      `;
      return;
    }

    listEl.innerHTML = state.jobs
      .map((job) => {
        const active = job.id === state.selectedJobId ? "is-active" : "";
        const lockBadge = job.is_locked
          ? `<span class="tu-status tu-status-missing"><i class="bi bi-lock-fill"></i>Locked</span>`
          : `<span class="tu-status tu-status-open"><i class="bi bi-geo-alt-fill"></i>Open</span>`;
        const pendingBadge =
          job.is_owner && job.pending_count > 0
            ? `<span class="tu-status tu-status-pending">${job.pending_count} pending</span>`
            : "";
        const myReqBadge =
          ROLE_MODE === "provider" && job.my_request
            ? `<span class="tu-status tu-status-${job.my_request.status.toLowerCase()}">${escapeHtml(job.my_request.status)}</span>`
            : "";

        return `
          <button type="button" class="tu-drawer-card text-start w-100 ${active}" data-drawer-job="${job.id}">
            <div class="d-flex justify-content-between align-items-start gap-2 mb-1">
              <span class="badge bg-light text-dark border fw-medium">${escapeHtml(job.category_name)}</span>
              <div class="d-flex gap-1 flex-wrap justify-content-end">
                ${pendingBadge}${myReqBadge}${lockBadge}
              </div>
            </div>
            <div class="fw-semibold text-dark small mb-1">${escapeHtml(job.title)}</div>
            <div class="small text-muted text-truncate mb-2">${escapeHtml(job.description)}</div>
            <div class="d-flex justify-content-between align-items-center small text-muted pt-2 border-top">
              <span><i class="bi bi-geo-alt-fill text-danger me-1"></i>Brgy. ${escapeHtml(job.barangay)}</span>
              <span><i class="bi bi-people-fill me-1"></i>${job.workforce_needed} needed</span>
            </div>
          </button>
        `;
      })
      .join("");

    listEl.querySelectorAll("[data-drawer-job]").forEach((btn) => {
      btn.addEventListener("click", () => {
        selectJob(parseInt(btn.dataset.drawerJob, 10));
      });
    });
  }

  function renderJobDetailSheet() {
    const sheet = document.getElementById("tu-job-detail-sheet");
    if (!sheet) return;

    const job = state.jobs.find((j) => j.id === state.selectedJobId);
    if (!job) {
      sheet.classList.add("d-none");
      sheet.innerHTML = "";
      return;
    }

    const clientVerifiedBadge = job.client.is_verified
      ? `<span class="tu-status tu-status-approved"><i class="bi bi-patch-check-fill"></i>Verified Client</span>`
      : `<span class="tu-status tu-status-pending">Unverified Client</span>`;

    const clientDocsHtml = job.client.verified_docs.length
      ? job.client.verified_docs
          .map((d) => `<span class="badge bg-light text-dark border fw-normal">${escapeHtml(d)}</span>`)
          .join(" ")
      : `<span class="small text-muted">No verified documents on file yet</span>`;

    let rolePanelHtml = "";

    if (ROLE_MODE === "client" && job.is_owner) {
      const reqItems = job.requests.length
        ? job.requests
            .map((req) => {
              const verifiedTag = req.is_verified
                ? `<span class="tu-status tu-status-approved"><i class="bi bi-patch-check-fill"></i>Verified</span>`
                : `<span class="tu-status tu-status-pending">Unverified</span>`;
              const docsChips = req.verified_docs.length
                ? req.verified_docs
                    .map((d) => `<span class="badge bg-white text-dark border fw-normal">${escapeHtml(d)}</span>`)
                    .join(" ")
                : `<span class="small text-muted">Pending credential docs</span>`;
              let actionButtons = "";
              if (req.status === "PENDING") {
                actionButtons = `
                  <div class="d-flex gap-1 mt-2">
                    <button type="button" class="btn btn-warning btn-sm" data-decision-url="${escapeHtml(req.decision_url)}" data-decision="approve">
                      <i class="bi bi-check-lg me-1"></i>Approve
                    </button>
                    <button type="button" class="btn tu-btn-ghost btn-sm text-danger" data-decision-url="${escapeHtml(req.decision_url)}" data-decision="disapprove">
                      Disapprove
                    </button>
                  </div>
                `;
              } else if (req.status === "APPROVED") {
                actionButtons = `
                  <div class="d-flex gap-1 mt-2">
                    <button type="button" class="btn btn-dark btn-sm" data-complete-url="${escapeHtml(req.complete_url)}">
                      <i class="bi bi-check2-circle me-1"></i>Mark Completed
                    </button>
                  </div>
                `;
              } else if (req.status === "COMPLETED" && !req.has_client_review) {
                actionButtons = `
                  <div class="d-flex gap-1 mt-2">
                    <a href="${escapeHtml(req.review_url)}" class="btn btn-warning btn-sm">
                      <i class="bi bi-star-fill me-1"></i>Rate Provider (1–5★)
                    </a>
                  </div>
                `;
              }
              return `
                <div class="p-2 px-3 rounded-3 border" style="background: var(--tu-canvas);">
                  <div class="d-flex justify-content-between align-items-center gap-2">
                    <div class="fw-semibold small text-dark">
                      ${
                        req.profile_url
                          ? `<a href="${escapeHtml(req.profile_url)}" class="text-decoration-none">${escapeHtml(req.provider_name)}</a>`
                          : escapeHtml(req.provider_name)
                      }
                      <span class="text-muted fw-normal ms-1"><i class="bi bi-star-fill text-warning"></i> ${escapeHtml(req.avg_rating)}</span>
                    </div>
                    <div class="d-flex gap-1">
                      ${verifiedTag}
                      <span class="tu-status tu-status-${req.status.toLowerCase()}">${escapeHtml(req.status)}</span>
                    </div>
                  </div>
                  <div class="small text-muted mt-1">${escapeHtml(req.message)}</div>
                  <div class="d-flex flex-wrap gap-1 mt-2">${docsChips}</div>
                  ${actionButtons}
                </div>
              `;
            })
            .join("")
        : `<div class="small text-muted">No Service Provider requests yet for this job.</div>`;

      rolePanelHtml = `
        <div class="d-flex flex-wrap align-items-center justify-content-between gap-2 pt-3 border-top">
          <button
            type="button"
            class="btn ${job.is_locked ? "btn-warning" : "tu-btn-ghost"} btn-sm"
            data-toggle-lock-url="${escapeHtml(job.toggle_lock_url)}"
          >
            <i class="bi ${job.is_locked ? "bi-unlock-fill" : "bi-lock-fill"} me-1"></i>
            ${job.is_locked ? "Unlock Job (Allow Requests)" : "Lock Job (Block Requests)"}
          </button>
          <span class="small text-muted">${job.approved_count} / ${job.workforce_needed} approved</span>
        </div>
        <div class="mt-3 pt-3 border-top">
          <div class="small fw-semibold text-dark mb-2">Service Provider Requests (${job.requests.length})</div>
          <div class="d-flex flex-column gap-2" style="max-height: 190px; overflow-y: auto;">
            ${reqItems}
          </div>
        </div>
      `;
    } else if (ROLE_MODE === "provider") {
      let requestBox = "";
      if (job.my_request) {
        let followUp = "";
        if (job.my_request.status === "APPROVED") {
          followUp = `
            <button type="button" class="btn btn-dark btn-sm w-100 mt-2" data-complete-url="${escapeHtml(job.my_request.complete_url)}">
              <i class="bi bi-check2-circle me-1"></i>Mark Job Completed
            </button>
          `;
        } else if (job.my_request.status === "COMPLETED" && !job.my_request.has_provider_review) {
          followUp = `
            <a href="${escapeHtml(job.my_request.review_url)}" class="btn btn-warning btn-sm w-100 mt-2">
              <i class="bi bi-star-fill me-1"></i>Rate Client (1–5★)
            </a>
          `;
        }
        requestBox = `
          <div class="p-2 px-3 rounded-3 border small d-flex justify-content-between align-items-center" style="background: var(--tu-canvas);">
            <span>Your request status:</span>
            <span class="tu-status tu-status-${job.my_request.status.toLowerCase()}">${escapeHtml(job.my_request.status)}</span>
          </div>
          ${followUp}
        `;
      } else if (job.is_locked) {
        requestBox = `
          <div class="p-2 px-3 rounded-3 border small text-muted" style="background: var(--tu-canvas);">
            <i class="bi bi-lock-fill me-1"></i>This job is locked by the client and currently not accepting requests.
          </div>
        `;
      } else {
        requestBox = `
          <form id="tu-provider-request-form" data-request-url="${escapeHtml(job.request_url)}" class="d-flex flex-column gap-2">
            <input
              type="text"
              name="message"
              class="form-control form-control-sm"
              placeholder="Short note to client (tools, availability, crew size)..."
            >
            <button type="submit" class="btn btn-warning btn-sm w-100">
              <i class="bi bi-send-fill me-1"></i>Request This Job
            </button>
          </form>
        `;
      }

      rolePanelHtml = `
        <div class="pt-3 border-top">
          <div class="d-flex justify-content-between align-items-center mb-1">
            <span class="small fw-semibold text-dark">
              Posted by
              <a href="${escapeHtml(job.client.profile_url)}" class="text-decoration-none">${escapeHtml(job.client.name)}</a>
              <span class="text-muted fw-normal ms-1"><i class="bi bi-star-fill text-warning"></i> ${escapeHtml(job.client.avg_rating)}</span>
            </span>
            ${clientVerifiedBadge}
          </div>
          <div class="small text-muted mb-2">Client Documentation:</div>
          <div class="d-flex flex-wrap gap-1 mb-3">${clientDocsHtml}</div>
          ${requestBox}
        </div>
      `;
    } else if (ROLE_MODE === "admin") {
      rolePanelHtml = `
        <div class="pt-3 border-top">
          <div class="d-flex justify-content-between align-items-center mb-1">
            <span class="small fw-semibold text-dark">
              Client: <a href="${escapeHtml(job.client.profile_url)}" class="text-decoration-none">${escapeHtml(job.client.name)}</a>
            </span>
            ${clientVerifiedBadge}
          </div>
          <div class="d-flex flex-wrap gap-1 mb-2">${clientDocsHtml}</div>
          <div class="small text-muted">
            Incoming requests: <strong>${job.requests.length}</strong> (${job.approved_count} approved, ${job.pending_count} pending)
          </div>
        </div>
      `;
    } else {
      rolePanelHtml = `
        <div class="pt-3 border-top d-flex justify-content-between align-items-center gap-2">
          <span class="small text-muted">Sign in to request this job or view client credentials.</span>
          <a href="/accounts/login/" class="btn btn-dark btn-sm">Sign In</a>
        </div>
      `;
    }

    sheet.innerHTML = `
      <div class="d-flex justify-content-between align-items-start gap-2 mb-2">
        <div class="d-flex flex-wrap align-items-center gap-1">
          <span class="badge bg-light text-dark border">${escapeHtml(job.category_name)}</span>
          <span class="tu-status ${job.is_locked ? "tu-status-missing" : "tu-status-open"}">
            <i class="bi ${job.is_locked ? "bi-lock-fill" : "bi-unlock-fill"}"></i>
            ${job.is_locked ? "Locked" : "Open"}
          </span>
          <span class="badge bg-light text-dark border">
            <i class="bi bi-people-fill me-1"></i>${job.workforce_needed} needed
          </span>
        </div>
        <button type="button" class="btn-close btn-sm" id="tu-close-detail-sheet" aria-label="Close job details"></button>
      </div>
      <h2 class="h6 fw-bold text-dark mb-1">${escapeHtml(job.title)}</h2>
      <div class="small text-muted mb-2">
        <i class="bi bi-geo-alt-fill text-danger me-1"></i>${escapeHtml(job.address)} (Brgy. ${escapeHtml(job.barangay)})
      </div>
      <p class="small text-dark mb-3">${escapeHtml(job.description)}</p>
      ${rolePanelHtml}
    `;

    sheet.classList.remove("d-none");

    sheet.querySelector("#tu-close-detail-sheet")?.addEventListener("click", () => {
      state.selectedJobId = null;
      renderPins();
      renderDrawerList();
      renderJobDetailSheet();
    });

    sheet.querySelector("[data-toggle-lock-url]")?.addEventListener("click", async (e) => {
      const btn = e.currentTarget;
      btn.disabled = true;
      await postMapAction(btn.dataset.toggleLockUrl, {});
    });

    sheet.querySelectorAll("[data-decision-url]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        btn.disabled = true;
        await postMapAction(btn.dataset.decisionUrl, { decision: btn.dataset.decision });
      });
    });

    sheet.querySelectorAll("[data-complete-url]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        btn.disabled = true;
        await postMapAction(btn.dataset.completeUrl, {});
      });
    });

    const reqForm = sheet.querySelector("#tu-provider-request-form");
    if (reqForm) {
      reqForm.addEventListener("submit", async (e) => {
        e.preventDefault();
        const formData = new FormData(reqForm);
        await postMapAction(reqForm.dataset.requestUrl, {
          message: formData.get("message") || "",
        });
      });
    }
  }

  function selectJob(jobId) {
    state.selectedJobId = jobId;
    const job = state.jobs.find((j) => j.id === jobId);
    if (job) {
      panToCoords(job.latitude, job.longitude, 16);
    }
    renderPins();
    renderDrawerList();
    renderJobDetailSheet();
  }

  function upsertJob(updatedJob) {
    const idx = state.jobs.findIndex((j) => j.id === updatedJob.id);
    if (idx >= 0) {
      state.jobs[idx] = updatedJob;
    } else {
      state.jobs.unshift(updatedJob);
    }
    state.selectedJobId = updatedJob.id;
    renderPins();
    renderDrawerList();
    renderJobDetailSheet();
  }

  async function postMapAction(url, payload) {
    const body = new URLSearchParams(payload);
    try {
      const resp = await fetch(url, {
        method: "POST",
        headers: {
          "X-CSRFToken": getCsrfToken(),
          "X-Requested-With": "XMLHttpRequest",
          Accept: "application/json",
        },
        body,
      });
      const data = await resp.json();
      if (!resp.ok || !data.ok) {
        showToast(data.error || "Unable to complete action.", true);
        renderJobDetailSheet();
        return;
      }
      if (data.job) upsertJob(data.job);
      showToast(data.message || "Updated successfully.");
    } catch {
      showToast("Network error while updating job.", true);
    }
  }

  /* =========================================================================
     Live 25% Drawer Filtering, Client Post Job Form & Admin Tabs
     ========================================================================= */
  function initDrawerControls() {
    const filterForm = document.getElementById("tu-map-filter-form");
    const lockInput = filterForm?.querySelector("input[name='lock_state']");
    const lockButtons = filterForm?.querySelectorAll("[data-lock-filter]") || [];
    let debounceTimer = null;

    async function refreshJobsFromApi() {
      if (!filterForm) return;
      const params = new URLSearchParams(new FormData(filterForm));
      for (const [k, v] of [...params.entries()]) {
        if (!v.trim()) params.delete(k);
      }
      try {
        const resp = await fetch(`${JOBS_API_URL}?${params.toString()}`, {
          headers: { "X-Requested-With": "XMLHttpRequest", Accept: "application/json" },
        });
        if (!resp.ok) return;
        const data = await resp.json();
        state.jobs = data.jobs || [];
        if (state.selectedJobId && !state.jobs.some((j) => j.id === state.selectedJobId)) {
          state.selectedJobId = null;
        }
        renderPins();
        renderDrawerList();
        renderJobDetailSheet();
      } catch {
        // Keep current list on transient error
      }
    }

    if (filterForm) {
      filterForm.addEventListener("submit", (e) => {
        e.preventDefault();
        refreshJobsFromApi();
      });
      filterForm.querySelector("input[name='q']")?.addEventListener("input", () => {
        window.clearTimeout(debounceTimer);
        debounceTimer = window.setTimeout(refreshJobsFromApi, 220);
      });
      filterForm.querySelector("select[name='category']")?.addEventListener("change", refreshJobsFromApi);
      filterForm.querySelector("select[name='barangay']")?.addEventListener("change", refreshJobsFromApi);

      lockButtons.forEach((btn) => {
        btn.addEventListener("click", () => {
          if (lockInput) lockInput.value = btn.dataset.lockFilter || "";
          lockButtons.forEach((b) => b.classList.toggle("active", b === btn));
          refreshJobsFromApi();
        });
      });

      document.getElementById("tu-filter-reset")?.addEventListener("click", () => {
        filterForm.reset();
        if (lockInput) lockInput.value = "";
        lockButtons.forEach((b) => b.classList.toggle("active", (b.dataset.lockFilter || "") === ""));
        refreshJobsFromApi();
      });
    }

    // Admin drawer tab switcher (Jobs / Providers / Clients)
    const adminTabs = document.querySelectorAll("[data-admin-tab]");
    const panels = {
      jobs: document.getElementById("tu-drawer-jobs-panel"),
      providers: document.getElementById("tu-drawer-providers-panel"),
      clients: document.getElementById("tu-drawer-clients-panel"),
    };
    adminTabs.forEach((tab) => {
      tab.addEventListener("click", () => {
        const target = tab.dataset.adminTab;
        adminTabs.forEach((t) => {
          const isActive = t === tab;
          t.classList.toggle("btn-dark", isActive);
          t.classList.toggle("tu-btn-ghost", !isActive);
        });
        Object.entries(panels).forEach(([key, el]) => {
          if (el) el.classList.toggle("d-none", key !== target);
        });
        if (filterForm) filterForm.classList.toggle("d-none", target !== "jobs");
      });
    });

    // Client Job Creation Modal Form
    const postForm = document.getElementById("tu-post-job-form");
    const brgySelect = document.getElementById("job_barangay");
    if (brgySelect) {
      brgySelect.addEventListener("change", () => {
        const coords = BARANGAY_COORDS[brgySelect.value];
        if (coords) setModalCoords(coords.lat, coords.lng, false);
      });
    }

    if (postForm) {
      postForm.addEventListener("submit", async (e) => {
        e.preventDefault();
        const errBox = document.getElementById("tu-post-job-error");
        const submitBtn = document.getElementById("tu-post-job-submit");
        if (errBox) errBox.classList.add("d-none");
        if (submitBtn) submitBtn.disabled = true;

        try {
          const resp = await fetch(postForm.action, {
            method: "POST",
            headers: {
              "X-CSRFToken": getCsrfToken(),
              "X-Requested-With": "XMLHttpRequest",
              Accept: "application/json",
            },
            body: new URLSearchParams(new FormData(postForm)),
          });
          const data = await resp.json();
          if (!resp.ok || !data.ok) {
            if (errBox) {
              errBox.textContent = data.error || "Please check your job details.";
              errBox.classList.remove("d-none");
            }
            return;
          }
          clearDraftPin();
          if (data.job) upsertJob(data.job);
          postForm.reset();
          const modalEl = document.getElementById("postJobModal");
          if (modalEl && window.bootstrap) {
            window.bootstrap.Modal.getOrCreateInstance(modalEl).hide();
          }
          showToast(data.message || "Job pinned on Cebu City map.");
        } catch {
          if (errBox) {
            errBox.textContent = "Network error while saving job pin.";
            errBox.classList.remove("d-none");
          }
        } finally {
          if (submitBtn) submitBtn.disabled = false;
        }
      });
    }
  }

  document.addEventListener("DOMContentLoaded", () => {
    initDrawerControls();
    renderDrawerList();

    if (GOOGLE_MAPS_KEY) {
      window.initToolUpGoogleMap = initGoogleMap;
      const script = document.createElement("script");
      script.src = `https://maps.googleapis.com/maps/api/js?key=${encodeURIComponent(GOOGLE_MAPS_KEY)}&callback=initToolUpGoogleMap`;
      script.async = true;
      script.defer = true;
      script.onerror = () => initSlippyTileMap();
      document.head.appendChild(script);
    } else {
      initSlippyTileMap();
    }
  });
})();
