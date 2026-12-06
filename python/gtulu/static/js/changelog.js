let rmNodes = [];
let rmFree3D = false;
let rmShowLinear = true;
let rmCam = {yaw: 0, pitch: 0, zoom: 1.22, panX: 0, panY: 0};
let rmCamAnim = null;
let rmSelectedIdx = -1;
let rmLastProj = [];
let rmBound = false;
let rmDragging = false, rmPanMode = false, rmLastX = 0, rmLastY = 0;
let rmMouseX = -9999, rmMouseY = -9999, rmMouseInside = false, rmBlurRaf = 0;

// Saturated fulcrum color palette (checkpoints act as color anchors)
const FULCRUM_COLORS = {
    origin: [100, 116, 139],
    major: [245, 180, 24],
    minor: [168, 85, 247],
    patchPalette: [
        [56, 189, 248],  // sky cyan
        [52, 211, 153],  // emerald
        [244, 114, 182], // rose
        [96, 165, 250],  // cobalt
    ],
};

function rgbStr(rgb, alpha = 1) {
    return alpha >= 1
        ? `rgb(${rgb[0]},${rgb[1]},${rgb[2]})`
        : `rgba(${rgb[0]},${rgb[1]},${rgb[2]},${alpha})`;
}

function mixRgb(c1, c2, t) {
    // Subtle luminous nuance blend through the middle of each segment
    const s = t * t * (3 - 2 * t);
    const bell = Math.sin(Math.PI * t) * 26;
    const r = Math.min(255, Math.round(c1[0] + (c2[0] - c1[0]) * s + bell));
    const g = Math.min(255, Math.round(c1[1] + (c2[1] - c1[1]) * s + bell));
    const b = Math.min(255, Math.round(c1[2] + (c2[2] - c1[2]) * s + bell));
    return [r, g, b];
}

function parseSemverTuple(verStr) {
    const m = String(verStr || '0.0.0').match(/^(\d+)\.(\d+)\.(\d+)/);
    return m ? [parseInt(m[1], 10), parseInt(m[2], 10), parseInt(m[3], 10)] : [0, 0, 0];
}

function measureMessageStats(entry) {
    let chars = (entry.title || '').length;
    let bullets = 0;
    (entry.highlights || []).forEach(h => {
        bullets += 1;
        if (typeof h === 'string') chars += h.length;
        else {
            chars += (h.text || '').length;
            (h.sub || []).forEach(s => {
                bullets += 1;
                chars += s.length;
            });
        }
    });
    const factor = Math.max(0.45, Math.min(1.65, 0.40 + chars / 480.0));
    const cardWidth = chars > 450 ? 340 : (chars > 220 ? 315 : 285);
    const estLines = Math.max(2, Math.ceil(chars / (cardWidth / 7.2)) + bullets * 0.6);
    const estCardH = Math.min(285, Math.max(92, 58 + estLines * 15));
    return {chars, factor, cardWidth, estCardH};
}

function buildRoadmapNodes(changelogEntries) {
    const chrono = [...changelogEntries].reverse();
    let x = 0, z = 0;
    let prev = [0, 0, 0];
    let patchColorIdx = 0;
    const nodes = [];

    chrono.forEach((entry, idx) => {
        const sv = parseSemverTuple(entry.version);
        const isMajor = !!entry.major || (sv[0] > prev[0]);
        const isMinor = !isMajor && ((sv[1] > prev[1] && sv[2] === 0) || (idx === 0 && sv[1] > 0));
        const tier = isMajor ? 'major' : (isMinor ? 'minor' : 'patch');

        const {chars, factor, cardWidth, estCardH} = measureMessageStats(entry);
        const dir = (idx % 2 === 0) ? 1 : -1;
        const dx = Math.round(355 + 65 * factor);

        // Balanced swing height: snugly fits the larger card in its pocket without wild spikes
        const magY = Math.round(Math.max(estCardH + 38, 145 + 75 * factor));
        const y = dir * magY;

        const dz = isMajor ? 180 : (isMinor ? 75 : 0);
        z += dz;
        x += dx;
        prev = sv;

        let color;
        if (tier === 'major') color = FULCRUM_COLORS.major;
        else if (tier === 'minor') color = FULCRUM_COLORS.minor;
        else {
            color = FULCRUM_COLORS.patchPalette[patchColorIdx % FULCRUM_COLORS.patchPalette.length];
            patchColorIdx += 1;
        }

        nodes.push({idx, entry, tier, chars, cardWidth, dir, dx, dz, x, y, z, color});
    });
    return nodes;
}

function computePivot(nodes) {
    if (!nodes.length) return {x: 0, y: 0, z: 0};
    let sx = 0, sy = 0, sz = 0;
    nodes.forEach(n => {
        sx += n.x;
        sy += n.y;
        sz += n.z;
    });
    const d = nodes.length + 1;
    return {x: sx / d, y: sy / d, z: sz / d};
}

function projectPoint(wx, wy, wz, pivot, W, H, cam = rmCam) {
    if (!rmFree3D) {
        // Strictly 2D upright view with crisp oblique Z-displacement
        const ox = (wx - pivot.x) + wz * 0.56;
        const oy = (wy - pivot.y) + wz * 0.32;
        return {
            sx: W * 0.5 + cam.panX + ox * cam.zoom,
            sy: H * 0.5 + cam.panY - oy * cam.zoom,
            scale: cam.zoom,
            depth: wz,
        };
    }

    const px = wx - pivot.x;
    const py = wy - pivot.y;
    const pz = wz - pivot.z;

    const cy = Math.cos(cam.yaw), sy = Math.sin(cam.yaw);
    const x1 = px * cy + pz * sy;
    const z1 = -px * sy + pz * cy;

    const cp = Math.cos(cam.pitch), sp = Math.sin(cam.pitch);
    const y2 = py * cp - z1 * sp;
    const z2 = py * sp + z1 * cp;

    const fov = 1450;
    const denom = Math.max(320, fov + z2);
    const scale = (fov / denom) * cam.zoom;

    return {
        sx: W * 0.5 + cam.panX + x1 * scale,
        sy: H * 0.5 + cam.panY - y2 * scale,
        scale,
        depth: z2,
    };
}

// Quintic C2-smooth step: h(0)=h'(0)=h''(0)=0 and h(1)=1, h'(1)=h''(1)=0 (ZERO corners anywhere!)
function quintic(t) {
    return t * t * t * (10 + t * (-15 + 6 * t));
}

// Smooth swingy path: guarantees every checkpoint is a smooth differentiable extremum (dy/dx = 0)
function sampleSmoothSwingSegment(a, b, steps = 34) {
    const pts = [];
    const hasZTurn = Math.abs(b.z - a.z) > 1;
    // Smooth symmetric X-sway that vanishes cleanly with C2 continuity at endpoints
    const xSway = 22;

    for (let i = 0; i <= steps; i++) {
        const t = i / steps;
        const s = quintic(t);

        // Monotonic X + subtle C2 sway so segments feel gracefully curved
        const wx = a.x + (b.x - a.x) * t + Math.sin(Math.PI * 2 * t) * Math.sin(Math.PI * t) * xSway;
        const wy = a.y + (b.y - a.y) * s;

        // Steep yet strictly C2-smooth Z-transition bend between t=0.28 and t=0.72
        let zt = t;
        if (hasZTurn) {
            const u = Math.max(0, Math.min(1, (t - 0.28) / 0.44));
            zt = quintic(u);
        }
        const wz = a.z + (b.z - a.z) * zt;
        pts.push({wx, wy, wz, t, isElbow: hasZTurn && i === Math.round(steps * 0.5)});
    }
    return pts;
}

function animateCameraTo(target, durationMs = 280) {
    if (rmCamAnim) cancelAnimationFrame(rmCamAnim);
    const start = {...rmCam};
    const t0 = performance.now();

    const tick = (now) => {
        const u = Math.min(1, (now - t0) / durationMs);
        const e = 1 - Math.pow(1 - u, 3);
        rmCam.yaw = start.yaw + (target.yaw - start.yaw) * e;
        rmCam.pitch = start.pitch + (target.pitch - start.pitch) * e;
        rmCam.zoom = start.zoom + (target.zoom - start.zoom) * e;
        rmCam.panX = start.panX + (target.panX - start.panX) * e;
        rmCam.panY = start.panY + (target.panY - start.panY) * e;
        drawRoadmapFrame();
        if (u < 1) rmCamAnim = requestAnimationFrame(tick);
        else rmCamAnim = null;
    };
    rmCamAnim = requestAnimationFrame(tick);
}

function computeCenterPanForNode(idx, targetZoom, targetYaw, targetPitch) {
    const stage = document.getElementById('rmStage');
    const W = (stage && stage.clientWidth) || 900;
    const H = (stage && stage.clientHeight) || 540;
    const pivot = computePivot(rmNodes);
    const n = rmNodes[idx] || {x: 0, y: 0, z: 0, dir: 1};
    const probeCam = {yaw: targetYaw, pitch: targetPitch, zoom: targetZoom, panX: 0, panY: 0};
    const pocketBiasY = n.dir > 0 ? -75 : 75;
    const p = projectPoint(n.x, n.y + pocketBiasY, n.z, pivot, W, H, probeCam);
    return {
        yaw: targetYaw,
        pitch: targetPitch,
        zoom: targetZoom,
        panX: W * 0.5 - p.sx,
        panY: H * 0.5 - p.sy,
    };
}

function focusRoadmapIndex(idx, instant = false) {
    if (!rmNodes.length) return;
    const clamped = Math.max(0, Math.min(rmNodes.length - 1, idx));
    rmSelectedIdx = clamped;
    highlightLinearItem(clamped);

    const zTarget = Math.max(rmCam.zoom, 1.15);
    const tgt = computeCenterPanForNode(clamped, zTarget, rmCam.yaw, rmCam.pitch);
    if (instant) {
        Object.assign(rmCam, tgt);
        drawRoadmapFrame();
    } else {
        animateCameraTo(tgt);
    }
}

function focusLatestRoadmap(instant = false) {
    if (!rmNodes.length) return;
    const z = 1.22;
    rmSelectedIdx = rmNodes.length - 1;
    highlightLinearItem(rmSelectedIdx);
    const tgt = computeCenterPanForNode(rmSelectedIdx, z, rmCam.yaw, rmCam.pitch);
    if (instant) {
        Object.assign(rmCam, tgt);
        drawRoadmapFrame();
    } else {
        animateCameraTo(tgt);
    }
}

function stepRoadmap(delta) {
    if (!rmNodes.length) return;
    const base = rmSelectedIdx >= 0 ? rmSelectedIdx : rmNodes.length - 1;
    focusRoadmapIndex(base + delta);
}

function fitFullRoadmap() {
    const stage = document.getElementById('rmStage');
    if (!stage) return;
    const W = stage.clientWidth || 900;
    const last = rmNodes[rmNodes.length - 1];
    const spanX = last ? (last.x + (last.z * 0.56) + 460) : 700;
    const fitZoom = Math.max(0.32, Math.min(0.95, (W * 0.78) / Math.max(460, spanX)));
    animateCameraTo({yaw: rmCam.yaw, pitch: rmCam.pitch, zoom: fitZoom, panX: 0, panY: 0});
}

function toggleFree3D() {
    rmFree3D = !rmFree3D;
    const btn = document.getElementById('rmCamModeBtn');
    const hint = document.getElementById('rmHintBar');
    if (rmFree3D) {
        if (btn) btn.textContent = 'View: Free 3D';
        if (hint) hint.textContent = 'Free 3D — Left-Drag: Orbit • Middle-Drag (or Shift/Right): Pan • Wheel: Zoom • Hover card: Crisp';
        const tgt = computeCenterPanForNode(Math.max(0, rmSelectedIdx), rmCam.zoom, -0.38, 0.22);
        animateCameraTo(tgt);
    } else {
        if (btn) btn.textContent = 'View: 2D Pan';
        if (hint) hint.textContent = '2D Pan — Left/Middle Drag: Pan • Wheel: Zoom • Click Node/Card: Focus';
        const tgt = computeCenterPanForNode(Math.max(0, rmSelectedIdx), rmCam.zoom, 0, 0);
        animateCameraTo(tgt);
    }
}

function toggleLinearChangelog() {
    rmShowLinear = !rmShowLinear;
    document.getElementById('changelogLinearWrap').style.display = rmShowLinear ? 'block' : 'none';
    document.getElementById('rmLayout').classList.toggle('no-linear', !rmShowLinear);
    document.getElementById('rmLinearToggleBtn').textContent = rmShowLinear ? 'Hide List' : 'Show List';
    requestAnimationFrame(() => drawRoadmapFrame());
}

function highlightLinearItem(cidx) {
    document.querySelectorAll('#changelogBody .changelog-entry').forEach(el => {
        const active = parseInt(el.getAttribute('data-cidx'), 10) === cidx;
        el.classList.toggle('active', active);
        if (active) el.scrollIntoView({block: 'nearest', behavior: 'smooth'});
    });
}

function drawFlag(ctx, x, y, tier, scale) {
    const s = Math.max(0.82, Math.min(1.12, scale));
    const poleH = (tier === 'major' ? 46 : 34) * s;
    ctx.save();
    ctx.strokeStyle = tier === 'major' ? '#fde68a' : '#c4b5fd';
    ctx.lineWidth = 2.2;
    ctx.beginPath();
    ctx.moveTo(x, y);
    ctx.lineTo(x, y - poleH);
    ctx.stroke();

    const fw = (tier === 'major' ? 28 : 20) * s;
    const fh = (tier === 'major' ? 16 : 12) * s;
    ctx.fillStyle = tier === 'major' ? '#eab308' : '#a78bfa';
    ctx.beginPath();
    ctx.moveTo(x, y - poleH);
    ctx.lineTo(x + fw, y - poleH + fh * 0.45);
    ctx.lineTo(x, y - poleH + fh);
    ctx.closePath();
    ctx.fill();

    if (tier === 'major') {
        ctx.fillStyle = '#fef08a';
        ctx.font = 'bold 11px system-ui';
        ctx.fillText('★ MAJOR', x + fw + 4, y - poleH + fh * 0.7);
    }
    ctx.restore();
}

function updateCardFocusEffects() {
    rmBlurRaf = 0;
    const overlay = document.getElementById('rmOverlay');
    if (!overlay) return;

    const cards = Array.from(overlay.children);
    if (!cards.length) return;

    let refX = rmMouseX, refY = rmMouseY;
    if (!rmMouseInside && rmSelectedIdx >= 0 && cards[rmSelectedIdx]) {
        const sr = cards[rmSelectedIdx].getBoundingClientRect();
        refX = sr.left + sr.width * 0.5;
        refY = sr.top + sr.height * 0.5;
    }

    let nearestIdx = rmSelectedIdx;
    let minDist = Infinity;
    const dists = cards.map((card, i) => {
        if (card.style.display === 'none') return Infinity;
        const r = card.getBoundingClientRect();
        const dx = Math.max(r.left - refX, 0, refX - r.right);
        const dy = Math.max(r.top - refY, 0, refY - r.bottom);
        const d = Math.hypot(dx, dy);
        if (d < minDist) {
            minDist = d;
            nearestIdx = i;
        }
        return d;
    });

    cards.forEach((card, i) => {
        if (card.style.display === 'none') return;
        const d = dists[i];
        const isFocused = (i === nearestIdx) || (i === rmSelectedIdx);

        // Nearest / selected / default card gets just a tiny 0.25px micro-blur (0px on :hover); others blur & fade smoothly
        let blurPx;
        if (i === nearestIdx || (i === rmSelectedIdx && !rmMouseInside)) {
            blurPx = Math.min(0.45, 0.25 + d / 900);
        } else if (i === rmSelectedIdx) {
            blurPx = Math.min(0.65, 0.30 + d / 700);
        } else {
            blurPx = Math.max(1.0, Math.min(3.0, 0.9 + d / 160));
        }

        const opacity = isFocused ? 0.94 : Math.max(0.42, 0.68 - d / 950);
        card.style.filter = `blur(${blurPx.toFixed(2)}px)`;
        card.style.opacity = opacity.toFixed(2);
    });
}

function scheduleBlurUpdate() {
    if (!rmBlurRaf) {
        rmBlurRaf = requestAnimationFrame(updateCardFocusEffects);
    }
}

function syncCardOverlays(projectedNodes, W, H) {
    const overlay = document.getElementById('rmOverlay');
    if (!overlay) return;

    if (overlay.childElementCount !== rmNodes.length) {
        overlay.innerHTML = rmNodes.map((n, i) => {
            const dirCls = n.dir > 0 ? 'dir-below' : 'dir-above';
            const tierCls = `tier-${n.tier}`;
            return `
        <div class="rm-card ${dirCls} ${tierCls}" style="width:${n.cardWidth}px" data-idx="${i}" onclick="focusRoadmapIndex(${i})">
          <div class="rm-card-hdr">
            <span>v${n.entry.version}</span>
            <span class="rm-card-xyz">(${n.x}; ${n.y}; ${n.z})</span>
          </div>
          <div class="rm-card-title">${inlineMd(n.entry.title || '')}</div>
          <ul>${(n.entry.highlights || []).map(h => renderHighlightItem(h)).join('')}</ul>
        </div>
      `;
        }).join('');
    }

    const cards = overlay.children;
    for (let i = 0; i < rmNodes.length; i++) {
        const n = rmNodes[i];
        const p = projectedNodes[i];
        const card = cards[i];

        // Larger growth cap [0.72, 1.55] so changelog windows scale harmoniously with zoom
        const cardScale = Math.max(0.72, Math.min(1.55, p.scale));
        const pocketOffset = 26 * cardScale;
        const tx = p.sx;
        const ty = n.dir > 0 ? (p.sy + pocketOffset) : (p.sy - pocketOffset);

        card.style.left = `${tx.toFixed(1)}px`;
        card.style.top = `${ty.toFixed(1)}px`;
        card.style.transformOrigin = n.dir > 0 ? '50% 0%' : '50% 100%';
        card.style.transform = (n.dir > 0 ? 'translate(-50%, 0)' : 'translate(-50%, -100%)') + ` scale(${cardScale.toFixed(3)})`;
        card.style.zIndex = (i === rmSelectedIdx) ? '28' : String(10 + i);
        card.classList.toggle('selected', i === rmSelectedIdx);

        const outOfBounds = p.sx < -360 || p.sx > W + 360 || p.sy < -380 || p.sy > H + 380;
        card.style.display = outOfBounds ? 'none' : 'block';
    }
    scheduleBlurUpdate();
}

function drawRoadmapFrame() {
    const stage = document.getElementById('rmStage');
    const canvas = document.getElementById('rmCanvas');
    if (!stage || !canvas) return;

    const W = stage.clientWidth || 900;
    const H = stage.clientHeight || 540;
    const dpr = window.devicePixelRatio || 1;
    canvas.width = Math.round(W * dpr);
    canvas.height = Math.round(H * dpr);
    const ctx = canvas.getContext('2d');
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, W, H);

    const pivot = computePivot(rmNodes);
    const originPt = projectPoint(0, 0, 0, pivot, W, H);
    const projNodes = rmNodes.map(n => projectPoint(n.x, n.y, n.z, pivot, W, H));
    rmLastProj = projNodes;

    // Baseline y=0 axis + floor grid
    const floorY = -360;
    const maxX = Math.max(1500, (rmNodes.length ? rmNodes[rmNodes.length - 1].x : 800) + 520);
    const maxZ = Math.max(300, (rmNodes.length ? rmNodes[rmNodes.length - 1].z : 200) + 200);
    ctx.strokeStyle = 'rgba(74, 88, 114, 0.14)';
    ctx.lineWidth = 1;
    for (let gx = 0; gx <= maxX; gx += 300) {
        const a = projectPoint(gx, floorY, 0, pivot, W, H);
        const b = projectPoint(gx, floorY, maxZ, pivot, W, H);
        ctx.beginPath();
        ctx.moveTo(a.sx, a.sy);
        ctx.lineTo(b.sx, b.sy);
        ctx.stroke();
    }
    for (let gz = 0; gz <= maxZ; gz += 75) {
        const a = projectPoint(0, floorY, gz, pivot, W, H);
        const b = projectPoint(maxX, floorY, gz, pivot, W, H);
        ctx.beginPath();
        ctx.moveTo(a.sx, a.sy);
        ctx.lineTo(b.sx, b.sy);
        ctx.stroke();
    }

    // Subtle horizontal Y=0 centerline reference along current Z layers
    const a0 = projectPoint(0, 0, 0, pivot, W, H);
    const aEnd = projectPoint(maxX, 0, rmNodes.length ? rmNodes[rmNodes.length - 1].z : 0, pivot, W, H);
    ctx.strokeStyle = 'rgba(158, 203, 255, 0.12)';
    ctx.setLineDash([4, 6]);
    ctx.beginPath();
    ctx.moveTo(a0.sx, a0.sy);
    ctx.lineTo(aEnd.sx, aEnd.sy);
    ctx.stroke();
    ctx.setLineDash([]);

    // Continuous C2-smooth swingy path with blended RGB fulcrum colors
    const allNodes = [
        {x: 0, y: 0, z: 0, dir: 1, tier: 'origin', dz: 0, color: FULCRUM_COLORS.origin},
        ...rmNodes,
    ];
    for (let i = 1; i < allNodes.length; i++) {
        const a = allNodes[i - 1], b = allNodes[i];
        const samples = sampleSmoothSwingSegment(a, b, 34);
        const projSamples = samples.map(pt => ({
            ...pt,
            sp: projectPoint(pt.wx, pt.wy, pt.wz, pivot, W, H),
            fp: projectPoint(pt.wx, floorY, pt.wz, pivot, W, H),
        }));

        // Shadow curve on floor
        ctx.strokeStyle = 'rgba(0, 0, 0, 0.35)';
        ctx.lineWidth = 3;
        ctx.beginPath();
        projSamples.forEach((pt, si) => {
            if (si === 0) ctx.moveTo(pt.fp.sx, pt.fp.sy);
            else ctx.lineTo(pt.fp.sx, pt.fp.sy);
        });
        ctx.stroke();

        // Soft outer luminous halo + crisp inner tube, blended sub-segment by sub-segment!
        ctx.lineCap = 'round';
        ctx.lineJoin = 'round';
        for (let si = 1; si < projSamples.length; si++) {
            const p0 = projSamples[si - 1];
            const p1 = projSamples[si];
            const midT = (p0.t + p1.t) * 0.5;
            const col = mixRgb(a.color, b.color, midT);

            ctx.strokeStyle = rgbStr(col, 0.18);
            ctx.lineWidth = b.dz > 0 ? 11 : 9;
            ctx.beginPath();
            ctx.moveTo(p0.sp.sx, p0.sp.sy);
            ctx.lineTo(p1.sp.sx, p1.sp.sy);
            ctx.stroke();

            ctx.strokeStyle = rgbStr(col, 0.96);
            ctx.lineWidth = b.dz > 0 ? 4.4 : 3.6;
            ctx.beginPath();
            ctx.moveTo(p0.sp.sx, p0.sp.sy);
            ctx.lineTo(p1.sp.sx, p1.sp.sy);
            ctx.stroke();
        }

        const elbow = projSamples.find(pt => pt.isElbow);
        if (elbow) {
            ctx.beginPath();
            ctx.arc(elbow.sp.sx, elbow.sp.sy, 4.5, 0, Math.PI * 2);
            ctx.fillStyle = rgbStr(b.color);
            ctx.fill();
            ctx.fillStyle = 'rgba(220, 208, 255, 0.9)';
            ctx.font = 'bold 10px Consolas';
            ctx.fillText(`ΔZ+${b.dz}`, elbow.sp.sx + 8, elbow.sp.sy - 6);
        }
    }

    // Smooth C2 curved semi-line with holes extending ahead into future updates
    const lastNode = rmNodes[rmNodes.length - 1] || {x: 0, y: 0, z: 0, dir: -1, color: FULCRUM_COLORS.origin};
    const futTarget = {x: lastNode.x + 380, y: (-lastNode.dir) * 195, z: lastNode.z, dir: -lastNode.dir};
    const futSamples = sampleSmoothSwingSegment(lastNode, futTarget, 22);
    ctx.strokeStyle = rgbStr(lastNode.color, 0.42);
    ctx.lineWidth = 2.4;
    ctx.setLineDash([7, 9]);
    ctx.beginPath();
    futSamples.forEach((pt, si) => {
        const sp = projectPoint(pt.wx, pt.wy, pt.wz, pivot, W, H);
        if (si === 0) ctx.moveTo(sp.sx, sp.sy);
        else ctx.lineTo(sp.sx, sp.sy);
    });
    ctx.stroke();
    ctx.setLineDash([]);
    [7, 14, 21].forEach(idxS => {
        const pt = futSamples[idxS];
        const sp = projectPoint(pt.wx, pt.wy, pt.wz, pivot, W, H);
        ctx.beginPath();
        ctx.arc(sp.sx, sp.sy, 5, 0, Math.PI * 2);
        ctx.fillStyle = '#0c1016';
        ctx.fill();
        ctx.strokeStyle = 'rgba(158, 203, 255, 0.72)';
        ctx.lineWidth = 1.8;
        ctx.stroke();
    });
    const futEndP = projectPoint(futTarget.x, futTarget.y, futTarget.z, pivot, W, H);
    ctx.fillStyle = 'rgba(158, 203, 255, 0.7)';
    ctx.font = 'italic 11px system-ui';
    ctx.fillText('Future updates...', futEndP.sx + 10, futEndP.sy + 4);

    // Origin (0;0;0) node
    ctx.beginPath();
    ctx.arc(originPt.sx, originPt.sy, 6.5, 0, Math.PI * 2);
    ctx.fillStyle = rgbStr(FULCRUM_COLORS.origin);
    ctx.fill();
    ctx.fillStyle = '#e6edf3';
    ctx.font = 'bold 11px Consolas';
    ctx.fillText('Origin (0; 0; 0)', originPt.sx - 44, originPt.sy + 18);

    // Checkpoints (saturated color fulcrums) + pocket tethers + flags
    rmNodes.forEach((n, i) => {
        const p = projNodes[i];
        const cardScale = Math.max(0.72, Math.min(1.55, p.scale));

        ctx.strokeStyle = rgbStr(n.color, 0.62);
        ctx.lineWidth = 1.6;
        const pocketY = p.sy + (n.dir > 0 ? 26 : -26) * cardScale;   // where the card hangs (same offset as syncCardOverlays)
        ctx.beginPath();
        ctx.moveTo(p.sx, p.sy);
        ctx.lineTo(p.sx, pocketY);
        ctx.stroke();

        if (n.tier === 'minor' || n.tier === 'major') {
            drawFlag(ctx, p.sx, p.sy, n.tier, p.scale);
        }

        const rad = (n.tier === 'major' ? 10.5 : (n.tier === 'minor' ? 9 : 7.5)) * Math.max(0.82, Math.min(1.12, p.scale));
        ctx.beginPath();
        ctx.arc(p.sx, p.sy, rad + 6, 0, Math.PI * 2);
        ctx.fillStyle = rgbStr(n.color, i === rmSelectedIdx ? 0.34 : 0.16);
        ctx.fill();

        ctx.beginPath();
        ctx.arc(p.sx, p.sy, rad, 0, Math.PI * 2);
        ctx.fillStyle = rgbStr(n.color);
        ctx.fill();
        ctx.lineWidth = 2.2;
        ctx.strokeStyle = '#0c1016';
        ctx.stroke();
    });

    syncCardOverlays(projNodes, W, H);
}

function bindRoadmapInteractions() {
    if (rmBound) return;
    const stage = document.getElementById('rmStage');
    if (!stage) return;
    rmBound = true;

    stage.addEventListener('contextmenu', e => e.preventDefault());
    stage.addEventListener('mousedown', e => {
        if (e.button === 1) e.preventDefault(); // Prevent browser middle-click scroll circle
        if (e.target.closest('.rm-card')) return;
        if (rmCamAnim) {
            cancelAnimationFrame(rmCamAnim);
            rmCamAnim = null;
        }

        if (e.button === 0 && !e.shiftKey) {
            const rect = stage.getBoundingClientRect();
            const mx = e.clientX - rect.left, my = e.clientY - rect.top;
            for (let i = 0; i < rmLastProj.length; i++) {
                if (Math.hypot(mx - rmLastProj[i].sx, my - rmLastProj[i].sy) <= 16) {
                    focusRoadmapIndex(i);
                    return;
                }
            }
        }

        rmDragging = true;
        // Standard 3D consensus: Left-Drag=Orbit, Middle-Drag (or Shift/Right)=Pan; in 2D mode: Left or Middle=Pan
        rmPanMode = !rmFree3D || e.button === 1 || e.button === 2 || e.shiftKey;
        rmLastX = e.clientX;
        rmLastY = e.clientY;
    });

    stage.addEventListener('mousemove', e => {
        rmMouseX = e.clientX;
        rmMouseY = e.clientY;
        rmMouseInside = true;
        scheduleBlurUpdate();
    });
    stage.addEventListener('mouseleave', () => {
        rmMouseInside = false;
        scheduleBlurUpdate();
    });

    window.addEventListener('mousemove', e => {
        if (!rmDragging) return;
        const dx = e.clientX - rmLastX;
        const dy = e.clientY - rmLastY;
        rmLastX = e.clientX;
        rmLastY = e.clientY;
        if (rmPanMode) {
            rmCam.panX += dx;
            rmCam.panY += dy;
        } else {
            rmCam.yaw += dx * 0.0065;
            rmCam.pitch = Math.max(-1.1, Math.min(1.1, rmCam.pitch + dy * 0.0065));
        }
        drawRoadmapFrame();
    });
    window.addEventListener('mouseup', () => {
        rmDragging = false;
    });

    stage.addEventListener('wheel', e => {
        e.preventDefault();
        if (rmCamAnim) {
            cancelAnimationFrame(rmCamAnim);
            rmCamAnim = null;
        }
        const rect = stage.getBoundingClientRect();
        const mx = e.clientX - rect.left - rect.width * 0.5;
        const my = e.clientY - rect.top - rect.height * 0.5;
        const oldZoom = rmCam.zoom;
        const factor = e.deltaY < 0 ? 1.12 : 0.89;
        const newZoom = Math.max(0.28, Math.min(2.2, oldZoom * factor));
        const ratio = newZoom / oldZoom;
        rmCam.panX = mx - (mx - rmCam.panX) * ratio;
        rmCam.panY = my - (my - rmCam.panY) * ratio;
        rmCam.zoom = newZoom;
        drawRoadmapFrame();
    }, {passive: false});

    window.addEventListener('keydown', e => {
        if (currentView !== 'changelog') return;
        if (e.key === 'ArrowLeft') stepRoadmap(-1);
        if (e.key === 'ArrowRight') stepRoadmap(1);
    });

    window.addEventListener('resize', () => {
        if (currentView === 'changelog') drawRoadmapFrame();
    });
}

function renderRoadmap3D(entries) {
    rmNodes = buildRoadmapNodes(entries || []);
    const overlay = document.getElementById('rmOverlay');
    if (overlay) overlay.innerHTML = '';

    const end = rmNodes[rmNodes.length - 1] || {x: 0, y: 0, z: 0};
    const hud = document.getElementById('rmJourneyHud');
    if (hud) {
        hud.textContent = `Roadmap: (0; 0; 0) ➔ (${end.x}; ${end.y}; ${end.z})`;
    }

    bindRoadmapInteractions();
    requestAnimationFrame(() => focusLatestRoadmap(true));
}