/* Shared by the standalone preview and existing idle-state containers. */
(() => {
  'use strict';
  const scriptURL = document.currentScript.src;
  const DEFAULTS = Object.freeze({
    RAIN_SPEED: 580, RAIN_COUNT: 110, RAIN_OPACITY: 0.8,
    BLUR_ENABLED: true, SIZE_MIN: 18, SIZE_MAX: 185,
    RAIN_TILT_DEG: 7,
    LOGO_SCALE: 0.79, LOGO_TOP: 0.093,
    BACKGROUND_SHARE: 0.71, FOREGROUND_SHARE: 0.035,
    LOOP_GAP_MIN: 8, LOOP_GAP_MAX: 70,
    CENTER_DENSITY: 0.48,
    SHOW_CONTROLS: false,
  });
  const W = 960, H = 540, MAX_DT = 0.05;
  const config = { ...DEFAULTS };
  // Apparent depth is made with size/color/composition, never different speeds.
  const LAYERS = Object.freeze([
    { name: 'background', size: [18, 42], alpha: [0.40, 0.64] },
    { name: 'middle', size: [40, 78], alpha: [0.76, 0.96] },
    { name: 'foreground', size: [125, 185], alpha: [0.88, 1] },
  ]);
  const host = document.getElementById('background-rain');
  if (!host) return;
  host.classList.add('liyu-standby');
  const stage = document.createElement('div');
  stage.className = 'standby-stage';
  const canvas = document.createElement('canvas');
  canvas.className = 'standby-rain';
  canvas.setAttribute('aria-hidden', 'true');
  const ctx = canvas.getContext('2d', { alpha: false });
  const logo = new Image();
  logo.className = 'standby-logo';
  logo.alt = '俚雨：選一把傘，看看今天下什麼雨。PICK AN UMBRELLA TO START';
  logo.src = new URL('./assets/上層.png', scriptURL).href;
  logo.draggable = false;
  stage.append(canvas, logo);
  host.replaceChildren(stage);

  // The supplied PNG is the only silhouette source. Keep its original alpha,
  // blue-gray shading, glow and aspect ratio; cache tone/blur variants once.
  const sprites = [];
  const rainImage = new Image();
  let imageReady = false;
  const SOURCE_WIDTH = 1024, SOURCE_HEIGHT = 1536;
  const BODY_HEIGHT = 762; // Pointed tip to rounded base within the padded PNG.
  rainImage.onload = () => {
    if (destroyed) return;
    for (const brightness of [1.24, 1, 0.87]) {
      const variants = [];
      for (const blur of [false, true]) {
        const sprite = document.createElement('canvas');
        sprite.width = SOURCE_WIDTH; sprite.height = SOURCE_HEIGHT;
        const c = sprite.getContext('2d');
        c.filter = 'brightness(' + brightness + ')' + (blur ? ' blur(2px)' : '');
        c.drawImage(rainImage, 0, 0, SOURCE_WIDTH, SOURCE_HEIGHT);
        variants.push(sprite);
      }
      sprites.push(variants);
    }
    imageReady = true;
    draw();
  };
  rainImage.onerror = () => console.error('俚雨：無法載入雨滴 PNG', rainImage.src);
  rainImage.src = new URL('assets/raindrop.png', scriptURL).href;
  const drops = [];
  function newDrop(layer, index) {
    const profile = LAYERS[layer];
    const min = Math.max(config.SIZE_MIN, profile.size[0]);
    const max = Math.max(min, Math.min(config.SIZE_MAX, profile.size[1]));
    const bodyHeight = min + Math.random() * (max - min);
    const h = bodyHeight * SOURCE_HEIGHT / BODY_HEIGHT;
    let x;
    if (layer === 2) {
      // Persistent edge lanes: partially clipped close drops on both borders,
      // plus large drops in the upper/lower side regions as they travel down.
      const lanes = [-0.006, 1.006, 0.07, 0.93];
      x = (lanes[index % lanes.length] + (index % 4 > 1 ? (Math.random() - 0.5) * 0.025 : 0)) * W;
    } else {
      do { x = Math.random() * W; }
      while (x > W * 0.29 && x < W * 0.71 && Math.random() > config.CENTER_DENSITY);
    }
    // Different fixed offscreen gaps prevent a shared repeat beat without
    // changing any drop's speed or appearance during its lifetime.
    const gap = config.LOOP_GAP_MIN + Math.random() * (config.LOOP_GAP_MAX - config.LOOP_GAP_MIN);
    const phase = layer === 2 ? ((index % 4 + Math.random()) / 4) : Math.random();
    const angle = config.RAIN_TILT_DEG * Math.PI / 180;
    return { layer, x, gap, angle, slope: -Math.tan(angle), vertical: Math.cos(angle),
      y: phase * (H + h + gap) - h - gap,
      h, w: h * SOURCE_WIDTH / SOURCE_HEIGHT,
      sprite: layer,
      blur: layer === 2,
      alpha: profile.alpha[0] + Math.random() * (profile.alpha[1] - profile.alpha[0]) };
  }
  function syncCount() {
    const background = Math.round(config.RAIN_COUNT * config.BACKGROUND_SHARE);
    const foreground = Math.round(config.RAIN_COUNT * config.FOREGROUND_SHARE);
    const counts = [background, config.RAIN_COUNT - background - foreground, foreground];
    const next = [];
    for (let layer = 0; layer < LAYERS.length; layer++) {
      const existing = drops.filter(drop => drop.layer === layer);
      for (let i = 0; i < counts[layer]; i++) next.push(existing[i] || newDrop(layer, i));
    }
    drops.splice(0, drops.length, ...next);
  }
  syncCount();
  let dpr = 0;
  function resize() {
    dpr = window.devicePixelRatio || 1;
    const scale = Math.min(innerWidth / W, innerHeight / H);
    const width = W * scale, height = H * scale;
    Object.assign(stage.style, { width: width + 'px', height: height + 'px',
      left: (innerWidth - width) / 2 + 'px', top: (innerHeight - height) / 2 + 'px' });
    Object.assign(logo.style, { width: config.LOGO_SCALE * 100 + '%',
      height: config.LOGO_SCALE * 100 + '%', left: (1 - config.LOGO_SCALE) * 50 + '%',
      top: config.LOGO_TOP * 100 + '%' });
    canvas.width = Math.round(width * dpr); canvas.height = Math.round(height * dpr);
    ctx.setTransform(canvas.width / W, 0, 0, canvas.height / H, 0, 0);
    draw();
  }
  function draw() {
    ctx.globalAlpha = 1; ctx.fillStyle = '#fff'; ctx.fillRect(0, 0, W, H);
    if (!imageReady) return;
    for (const drop of drops) {
      ctx.globalAlpha = config.RAIN_OPACITY * drop.alpha;
      const center = dropCenter(drop);
      ctx.save();
      ctx.translate(center.x, center.y);
      ctx.rotate(drop.angle);
      ctx.drawImage(sprites[drop.sprite][Number(config.BLUR_ENABLED && drop.blur)],
        -drop.w / 2, -drop.h / 2, drop.w, drop.h);
      ctx.restore();
    }
    ctx.globalAlpha = 1;
  }
  function dropCenter(drop) {
    const y = drop.y + drop.h / 2;
    // Parallel oblique paths, anchored at mid-frame: no vanishing point,
    // perspective scaling or accumulated horizontal drift between loops.
    return { x: drop.x + (y - H / 2) * drop.slope, y };
  }
  let paused = false, last = null, frame = 0, destroyed = false;
  function active() { return !paused && !host.classList.contains('hide') && !document.hidden; }
  function tick(now) {
    frame = 0;
    if (!active() || destroyed) { last = null; return; }
    if (dpr !== (window.devicePixelRatio || 1)) resize();
    const dt = last === null ? 0 : Math.min(MAX_DT, Math.max(0, (now - last) / 1000));
    last = now;
    for (const drop of drops) {
      drop.y += config.RAIN_SPEED * drop.vertical * dt;
      if (drop.y >= H) {
        const period = H + drop.h + drop.gap;
        drop.y = ((drop.y + drop.h + drop.gap) % period) - drop.h - drop.gap;
      }
    }
    draw(); frame = requestAnimationFrame(tick);
  }
  function schedule() {
    last = null;
    if (!active() && frame) { cancelAnimationFrame(frame); frame = 0; }
    if (active() && !frame && !destroyed) frame = requestAnimationFrame(tick);
    panel.hidden = !config.SHOW_CONTROLS || host.classList.contains('hide');
  }
  const panel = document.createElement('div');
  panel.className = 'standby-controls';
  panel.setAttribute('aria-label', '待機動畫測試控制');
  for (const [key, title, min, max, step] of [
    ['RAIN_SPEED', '速度 px/s', 0, 1200, 10], ['RAIN_COUNT', '數量', 1, 300, 1],
    ['RAIN_OPACITY', '透明度', 0, 1, 0.01],
  ]) {
    const label = document.createElement('label');
    const input = document.createElement('input');
    const output = document.createElement('output');
    input.type = 'range'; Object.assign(input, { min, max, step, value: config[key] });
    input.dataset.key = key; output.value = config[key];
    input.addEventListener('input', () => { config[key] = Number(input.value); output.value = input.value; syncCount(); draw(); });
    label.append(title + ' ', input, output); panel.append(label);
  }
  const play = document.createElement('button');
  function setPaused(value) { paused = Boolean(value); play.textContent = paused ? '播放' : '暫停'; schedule(); }
  play.textContent = '暫停'; play.onclick = () => setPaused(!paused);
  const reset = document.createElement('button'); reset.textContent = '恢復預設值';
  reset.onclick = () => {
    const show = config.SHOW_CONTROLS;
    Object.assign(config, DEFAULTS, { SHOW_CONTROLS: show });
    syncCount();
    for (const input of panel.querySelectorAll('input')) {
      input.value = config[input.dataset.key]; input.nextElementSibling.value = input.value;
    }
    setPaused(false); draw();
  };
  panel.append(play, reset); document.body.append(panel);
  config.SHOW_CONTROLS = DEFAULTS.SHOW_CONTROLS || new URLSearchParams(location.search).get('standbyTest') === '1';
  const observer = new MutationObserver(schedule);
  observer.observe(host, { attributes: true, attributeFilter: ['class'] });
  window.addEventListener('resize', resize);
  document.addEventListener('visibilitychange', schedule);
  window.LiyuStandby = {
    config, defaults: DEFAULTS,
    show() { host.classList.remove('hide'); },
    hide() { host.classList.add('hide'); },
    pause() { setPaused(true); }, resume() { setPaused(false); },
    setControls(value) { config.SHOW_CONTROLS = Boolean(value); schedule(); },
    destroy() {
      destroyed = true; cancelAnimationFrame(frame); observer.disconnect();
      window.removeEventListener('resize', resize);
      document.removeEventListener('visibilitychange', schedule); panel.remove(); host.replaceChildren();
    },
  };
  resize(); schedule();
})();
