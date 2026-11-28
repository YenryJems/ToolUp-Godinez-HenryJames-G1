/* ToolUp Interactive 75|25 Cebu City GTA6-Style Monochrome Map Controller */
(function () {
  "use strict";

  const appEl = document.getElementById("cebu-map-app");
  if (!appEl) return;

  const ROLE_MODE = appEl.dataset.roleMode || "guest";
  const JOBS_API_URL = appEl.dataset.jobsApiUrl || "/map/api/jobs/";
  const GOOGLE_MAPS_KEY = (appEl.dataset.googleMapsKey || "").trim();
  const CENTER_LAT = parseFloat(appEl.dataset.centerLat || "10.3157");
  const CENTER_LNG = parseFloat(appEl.dataset.centerLng || "123.8854");

  const initialJobsEl = document.getElementById("tu-initial-jobs");
  const barangayCoordsEl = document.getElementById("tu-barangay-coords");
  const BARANGAY_COORDS = barangayCoordsEl ? JSON.parse(barangayCoordsEl.textContent) : {};

  const state = {
    jobs: initialJobsEl ? JSON.parse(initialJobsEl.textContent) : [],
    selectedJobId: null,
    engine: null, // "google" | "vector"
    gmap: null,
    gmarkers: new Map(),
    vector: {
      scale: 1,
      tx: 0,
      ty: 0,
      isDragging: false,
      dragMoved: false,
      startX: 0,
      startY: 0,
    },
  };

  // Cebu City bounding box for the GTA6 architectural vector projection
  const BOUNDS = {
    minLat: 10.268,
    maxLat: 10.376,
    minLng: 123.848,
    maxLng: 123.932,
  };
  const SVG_W = 1200;
  const SVG_H = 900;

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

  function latLngToSvg(lat, lng) {
    const x = ((lng - BOUNDS.minLng) / (BOUNDS.maxLng - BOUNDS.minLng)) * SVG_W;
    const y = (1 - (lat - BOUNDS.minLat) / (BOUNDS.maxLat - BOUNDS.minLat)) * SVG_H;
    return { x, y };
  }

  function svgToLatLng(x, y) {
    const lng = BOUNDS.minLng + (x / SVG_W) * (BOUNDS.maxLng - BOUNDS.minLng);
    const lat = BOUNDS.minLat + (1 - y / SVG_H) * (BOUNDS.maxLat - BOUNDS.minLat);
    return { lat, lng };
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
      const modal = window.bootstrap.Modal.getOrCreateInstance(modalEl);
      modal.show();
    }
  }

  /* =========================================================================
     GTA6-Style Monochrome Architectural Vector Map Engine (Zero-Key Fallback)
     ========================================================================= */
  function buildBuildingBlocksSvg() {
    // Deterministic architectural clusters of crisp white building blocks around Cebu City districts
    const districts = [
      { lat: 10.3304, lng: 123.8989, cols: 7, rows: 5, spread: 0.0085 }, // Lahug / IT Park
      { lat: 10.3452, lng: 123.9145, cols: 6, rows: 5, spread: 0.008 }, // Banilad
      { lat: 10.3198, lng: 123.9135, cols: 7, rows: 5, spread: 0.008 }, // Mabolo
      { lat: 10.3168, lng: 123.8902, cols: 6, rows: 5, spread: 0.0075 }, // Capitol Site / Fuente
      { lat: 10.3219, lng: 123.8803, cols: 6, rows: 4, spread: 0.0075 }, // Guadalupe
      { lat: 10.3017, lng: 123.8804, cols: 6, rows: 5, spread: 0.008 }, // Labangon
      { lat: 10.295, lng: 123.899, cols: 8, rows: 5, spread: 0.009 }, // Downtown / Colon / Santo Nino
      { lat: 10.3408, lng: 123.9041, cols: 5, rows: 4, spread: 0.007 }, // Apas
      { lat: 10.2896, lng: 123.8618, cols: 5, rows: 4, spread: 0.008 }, // Pardo / Basak
      { lat: 10.365, lng: 123.916, cols: 5, rows: 4, spread: 0.0075 }, // Talamban
    ];

    const parts = [];
    districts.forEach((d, dIdx) => {
      for (let r = 0; r < d.rows; r++) {
        for (let c = 0; c < d.cols; c++) {
          const seed = (dIdx * 31 + r * 17 + c * 13) % 11;
          if (seed === 0 || seed === 5) continue;
          const lat = d.lat + (r - d.rows / 2) * (d.spread / d.rows) * 1.45;
          const lng = d.lng + (c - d.cols / 2) * (d.spread / d.cols) * 1.65;
          const pt = latLngToSvg(lat, lng);
          const w = 13 + (seed % 4) * 5;
          const h = 10 + ((seed * 3) % 4) * 4;
          const depth = 3 + (seed % 3);
          parts.push(
            `<rect x="${(pt.x - w / 2 + depth).toFixed(1)}" y="${(pt.y - h / 2 + depth).toFixed(1)}" width="${w}" height="${h}" rx="2" fill="#cbd5e1" opacity="0.72"/>` +
              `<rect x="${(pt.x - w / 2).toFixed(1)}" y="${(pt.y - h / 2).toFixed(1)}" width="${w}" height="${h}" rx="2" fill="#ffffff" stroke="#d4d4d8" stroke-width="0.9"/>`
          );
        }
      }
    });
    return parts.join("");
  }

  function buildRoadNetworkSvg() {
    const arterialRoutes = [
      // Banilad - Talamban - Gorordo - Osmena Blvd - N. Bacalso Spine
      [
        [10.374, 123.92],
        [10.3452, 123.9145],
        [10.3304, 123.904],
        [10.3176, 123.8984],
        [10.3095, 123.8962],
        [10.296, 123.898],
        [10.2896, 123.873],
        [10.2738, 123.8547],
      ],
      // Escario - Capitol - Guadalupe - Labangon
      [
        [10.3304, 123.8989],
        [10.3168, 123.8902],
        [10.3219, 123.8803],
        [10.3017, 123.8804],
        [10.2896, 123.8618],
      ],
      // Mabolo - Kasambagan - Apas - IT Park Loop
      [
        [10.3198, 123.9135],
        [10.3274, 123.9096],
        [10.3408, 123.9041],
        [10.3304, 123.8989],
      ],
      // Coastal SRP / Port Road
      [
        [10.3198, 123.923],
        [10.304, 123.912],
        [10.292, 123.904],
        [10.279, 123.887],
        [10.268, 123.873],
      ],
    ];

    return arterialRoutes
      .map((pts) => {
        const d = pts
          .map((p, idx) => {
            const c = latLngToSvg(p[0], p[1]);
            return `${idx === 0 ? "M" : "L"}${c.x.toFixed(1)},${c.y.toFixed(1)}`;
          })
          .join(" ");
        return (
          `<path d="${d}" fill="none" stroke="#cfd4dc" stroke-width="10" stroke-linecap="round" stroke-linejoin="round"/>` +
          `<path d="${d}" fill="none" stroke="#f4f5f7" stroke-width="6.5" stroke-linecap="round" stroke-linejoin="round"/>`
        );
      })
      .join("");
  }

  function buildDistrictLabelsSvg() {
    const labels = [
      "Talamban",
      "Banilad",
      "Apas",
      "Lahug",
      "Mabolo",
      "Guadalupe",
      "Capitol Site",
      "Kamputhaw",
      "Labangon",
      "Santo Nino",
      "Basak Pardo",
    ];
    return labels
      .map((name) => {
        const pt = BARANGAY_COORDS[name];
        if (!pt) return "";
        const c = latLngToSvg(pt.lat, pt.lng);
        return `<text x="${c.x.toFixed(1)}" y="${(c.y + 24).toFixed(1)}" text-anchor="middle" fill="#64748b" font-size="11" font-weight="600" letter-spacing="0.08em" style="text-transform:uppercase;pointer-events:none;">${escapeHtml(name)}</text>`;
      })
      .join("");
  }

  function initVectorMap() {
    state.engine = "vector";
    const canvas = document.getElementById("tu-map-canvas");
    if (!canvas) return;

    const coastline = [
      [10.376, 123.932],
      [10.376, 123.928],
      [10.34, 123.926],
      [10.318, 123.924],
      [10.298, 123.908],
      [10.285, 123.896],
      [10.268, 123.882],
      [10.268, 123.932],
    ]
      .map((p) => {
        const c = latLngToSvg(p[0], p[1]);
        return `${c.x.toFixed(1)},${c.y.toFixed(1)}`;
      })
      .join(" ");

    canvas.innerHTML = `
      <svg id="tu-vector-svg" class="tu-vector-svg" viewBox="0 0 ${SVG_W} ${SVG_H}" preserveAspectRatio="xMidYMid slice">
        <defs>
          <pattern id="tu-grid" width="48" height="48" patternUnits="userSpaceOnUse">
            <path d="M 48 0 L 0 0 0 48" fill="none" stroke="#d9dde4" stroke-width="0.7"/>
          </pattern>
        </defs>
        <g id="tu-vector-viewport">
          <rect x="0" y="0" width="${SVG_W}" height="${SVG_H}" fill="#e6e8ec"/>
          <rect x="0" y="0" width="${SVG_W}" height="${SVG_H}" fill="url(#tu-grid)"/>
          <polygon points="${coastline}" fill="#d6dbe3" stroke="#c3cad5" stroke-width="1.5"/>
          <text x="${(SVG_W - 115).toFixed(0)}" y="${(SVG_H - 95).toFixed(0)}" fill="#94a3b8" font-size="13" font-weight="600" letter-spacing="0.16em">CEBU STRAIT</text>
          ${buildRoadNetworkSvg()}
          ${buildBuildingBlocksSvg()}
          ${buildDistrictLabelsSvg()}
          <g id="tu-vector-pins"></g>
        </g>
      </svg>
    `;

    const svg = document.getElementById("tu-vector-svg");
    const applyTransform = () => {
      const vp = document.getElementById("tu-vector-viewport");
      if (!vp) return;
      const { scale, tx, ty } = state.vector;
      vp.setAttribute("transform", `translate(${tx.toFixed(1)}, ${ty.toFixed(1)}) scale(${scale.toFixed(3)})`);
    };

    svg.addEventListener("mousedown", (e) => {
      if (e.target.closest("[data-job-pin]")) return;
      state.vector.isDragging = true;
      state.vector.dragMoved = false;
      state.vector.startX = e.clientX;
      state.vector.startY = e.clientY;
    });

    window.addEventListener("mousemove", (e) => {
      if (!state.vector.isDragging) return;
      const dx = e.clientX - state.vector.startX;
      const dy = e.clientY - state.vector.startY;
      if (Math.hypot(dx, dy) > 4) state.vector.dragMoved = true;
      state.vector.tx += dx;
      state.vector.ty += dy;
      state.vector.startX = e.clientX;
      state.vector.startY = e.clientY;
      applyTransform();
    });

    window.addEventListener("mouseup", () => {
      state.vector.isDragging = false;
    });

    svg.addEventListener("click", (e) => {
      if (state.vector.dragMoved) {
        state.vector.dragMoved = false;
        return;
      }
      const pin = e.target.closest("[data-job-pin]");
      if (pin) {
        selectJob(parseInt(pin.dataset.jobPin, 10));
        return;
      }
      if (ROLE_MODE === "client") {
        const rect = svg.getBoundingClientRect();
        const normX = ((e.clientX - rect.left) / rect.width) * SVG_W;
        const normY = ((e.clientY - rect.top) / rect.height) * SVG_H;
        const mapX = (normX - state.vector.tx) / state.vector.scale;
        const mapY = (normY - state.vector.ty) / state.vector.scale;
        const { lat, lng } = svgToLatLng(mapX, mapY);
        openClientPinModal(lat, lng);
      }
    });

    svg.addEventListener(
      "wheel",
      (e) => {
        e.preventDefault();
        const factor = e.deltaY < 0 ? 1.12 : 0.89;
        state.vector.scale = Math.min(2.8, Math.max(0.75, state.vector.scale * factor));
        applyTransform();
      },
      { passive: false }
    );

    document.getElementById("tu-zoom-in")?.addEventListener("click", () => {
      state.vector.scale = Math.min(2.8, state.vector.scale * 1.18);
      applyTransform();
    });
    document.getElementById("tu-zoom-out")?.addEventListener("click", () => {
      state.vector.scale = Math.max(0.75, state.vector.scale * 0.84);
      applyTransform();
    });
    document.getElementById("tu-zoom-reset")?.addEventListener("click", () => {
      state.vector.scale = 1;
      state.vector.tx = 0;
      state.vector.ty = 0;
      applyTransform();
    });

    renderPins();
  }

  function renderVectorPins() {
    const layer = document.getElementById("tu-vector-pins");
    if (!layer) return;
    layer.innerHTML = state.jobs
      .map((job) => {
        const pt = latLngToSvg(job.latitude, job.longitude);
        const isSelected = job.id === state.selectedJobId;
        const pinColor = job.is_locked ? "#71717a" : "#dc2626";
        const ring = isSelected
          ? `<circle cx="${pt.x.toFixed(1)}" cy="${pt.y.toFixed(1)}" r="20" fill="rgba(220,38,38,0.18)" stroke="#dc2626" stroke-width="1.5"/>`
          : "";
        return `
          <g class="tu-vector-pin ${isSelected ? "is-selected" : ""}" data-job-pin="${job.id}" style="cursor:pointer;">
            ${ring}
            <g transform="translate(${pt.x.toFixed(1)}, ${pt.y.toFixed(1)})">
              <path d="M0,-24 C-8.5,-24 -15,-17.5 -15,-9.5 C-15,-1.5 0,10 0,10 C0,10 15,-1.5 15,-9.5 C15,-17.5 8.5,-24 0,-24 Z"
                    fill="${pinColor}" stroke="#ffffff" stroke-width="2.2"/>
              <circle cx="0" cy="-10" r="4.5" fill="${job.is_locked ? "#e4e4e7" : "#facc15"}"/>
              <title>${escapeHtml(job.title)} — Brgy. ${escapeHtml(job.barangay)}</title>
            </g>
          </g>
        `;
      })
      .join("");
  }

  /* =========================================================================
     Google Maps JS API GTA6-Style Monochrome Renderer (When Key Configured)
     ========================================================================= */
  const GTA6_MONOCHROME_STYLES = [
    { elementType: "geometry", stylers: [{ color: "#e5e7eb" }] },
    { elementType: "labels.icon", stylers: [{ visibility: "off" }] },
    { elementType: "labels.text.fill", stylers: [{ color: "#6b7280" }] },
    { elementType: "labels.text.stroke", stylers: [{ color: "#ffffff" }] },
    { featureType: "landscape.man_made", elementType: "geometry.fill", stylers: [{ color: "#ffffff" }] },
    { featureType: "landscape.man_made", elementType: "geometry.stroke", stylers: [{ color: "#d4d4d8" }] },
    { featureType: "poi", stylers: [{ visibility: "off" }] },
    { featureType: "road", elementType: "geometry", stylers: [{ color: "#f8fafc" }] },
    { featureType: "road", elementType: "geometry.stroke", stylers: [{ color: "#d4d4d8" }] },
    { featureType: "road.arterial", elementType: "geometry", stylers: [{ color: "#ffffff" }] },
    { featureType: "water", elementType: "geometry", stylers: [{ color: "#d6dbe3" }] },
  ];

  function initGoogleMap() {
    state.engine = "google";
    const canvas = document.getElementById("tu-map-canvas");
    if (!canvas || !window.google?.maps) {
      initVectorMap();
      return;
    }

    state.gmap = new window.google.maps.Map(canvas, {
      center: { lat: CENTER_LAT, lng: CENTER_LNG },
      zoom: 13,
      styles: GTA6_MONOCHROME_STYLES,
      disableDefaultUI: true,
      clickableIcons: false,
    });

    if (ROLE_MODE === "client") {
      state.gmap.addListener("click", (e) => {
        openClientPinModal(e.latLng.lat(), e.latLng.lng());
      });
    }

    document.getElementById("tu-zoom-in")?.addEventListener("click", () => {
      state.gmap.setZoom(state.gmap.getZoom() + 1);
    });
    document.getElementById("tu-zoom-out")?.addEventListener("click", () => {
      state.gmap.setZoom(state.gmap.getZoom() - 1);
    });
    document.getElementById("tu-zoom-reset")?.addEventListener("click", () => {
      state.gmap.setCenter({ lat: CENTER_LAT, lng: CENTER_LNG });
      state.gmap.setZoom(13);
    });

    renderPins();
  }

  function renderGooglePins() {
    if (!state.gmap || !window.google?.maps) return;
    state.gmarkers.forEach((m) => m.setMap(null));
    state.gmarkers.clear();

    state.jobs.forEach((job) => {
      const marker = new window.google.maps.Marker({
        position: { lat: job.latitude, lng: job.longitude },
        map: state.gmap,
        title: `${job.title} — Brgy. ${job.barangay}`,
        icon: {
          path: "M12 2C8.13 2 5 5.13 5 9c0 5.25 7 13 7 13s7-7.75 7-13c0-3.87-3.13-7-7-7z",
          fillColor: job.is_locked ? "#71717a" : "#dc2626",
          fillOpacity: 1,
          strokeColor: "#ffffff",
          strokeWeight: 2,
          scale: job.id === state.selectedJobId ? 1.85 : 1.5,
          anchor: new window.google.maps.Point(12, 22),
        },
      });
      marker.addListener("click", () => selectJob(job.id));
      state.gmarkers.set(job.id, marker);
    });
  }

  function renderPins() {
    if (state.engine === "google") {
      renderGooglePins();
    } else {
      renderVectorPins();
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
                ? "Click 'Post Job on Map' or tap anywhere on Cebu City to register a location."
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
              const actionButtons =
                req.status === "PENDING"
                  ? `
                    <div class="d-flex gap-1 mt-2">
                      <button type="button" class="btn btn-warning btn-sm" data-decision-url="${escapeHtml(req.decision_url)}" data-decision="approve">
                        <i class="bi bi-check-lg me-1"></i>Approve
                      </button>
                      <button type="button" class="btn tu-btn-ghost btn-sm text-danger" data-decision-url="${escapeHtml(req.decision_url)}" data-decision="disapprove">
                        Disapprove
                      </button>
                    </div>
                  `
                  : "";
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
        requestBox = `
          <div class="p-2 px-3 rounded-3 border small d-flex justify-content-between align-items-center" style="background: var(--tu-canvas);">
            <span>Your request status:</span>
            <span class="tu-status tu-status-${job.my_request.status.toLowerCase()}">${escapeHtml(job.my_request.status)}</span>
          </div>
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
            <span class="small fw-semibold text-dark">Posted by ${escapeHtml(job.client.name)}</span>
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
            <span class="small fw-semibold text-dark">Client: ${escapeHtml(job.client.name)}</span>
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
    if (job && state.engine === "google" && state.gmap) {
      state.gmap.panTo({ lat: job.latitude, lng: job.longitude });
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
      script.onerror = () => initVectorMap();
      document.head.appendChild(script);
    } else {
      initVectorMap();
    }
  });
})();
