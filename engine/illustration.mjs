// Local colours for original landscape artwork. Never modify the player's dark theme.
export const artColors = Object.freeze({
  ink: '#112544', muted: '#49617d', blue: '#2154d9', teal: '#017e72',
  rim: '#7ed4c4', amber: '#b64b15', goal: '#ffbd7a', paper: '#ffffff'
});

function ramp(ctx, x0, y0, x1, y1, colors) {
  const g = ctx.createLinearGradient(x0, y0, x1, y1);
  colors.forEach((c, i) => g.addColorStop(i / (colors.length - 1), c));
  return g;
}

// Side-lit material for a solid object. Use object coordinates, not screen coordinates.
export function enamel(ctx, left, width, light, body, shade) {
  if (!Number.isFinite(left) || !Number.isFinite(width) || width <= 0) throw Error('enamel: invalid span');
  return ramp(ctx, left, 0, left + width, 0, [light, body, shade]);
}

export function groundShadow(ctx, x, y, rx, ry) {
  if (![x, y, rx, ry].every(Number.isFinite) || rx <= 0 || ry <= 0) throw Error('groundShadow: invalid ellipse');
  ctx.save();
  try {
    ctx.translate(x, y); ctx.scale(rx, ry);
    const shade = ctx.createRadialGradient(0, 0, 0, 0, 0, 1);
    shade.addColorStop(0, 'rgba(27,57,102,.34)'); shade.addColorStop(1, 'rgba(27,57,102,0)');
    ctx.fillStyle = shade; ctx.fillRect(-1, -1, 2, 2);
  } finally { ctx.restore(); }
}

// Draw on the output canvas so the normal on-screen text audit sees every label.
// The callback uses local coordinates and inherits alpha. Pass its `a` to core helpers
// that set globalAlpha themselves. No frame cache or animation state.
export function lightStage(ctx, { x, y, w, h }, alpha, draw, { horizon = null, radius = 24 } = {}) {
  if (![x, y, w, h, alpha, radius].every(Number.isFinite) || w <= 0 || h <= 0 || radius < 0 ||
      alpha < 0 || alpha > 1 || typeof draw !== 'function' ||
      (horizon !== null && !(Number.isFinite(horizon) && horizon > 0 && horizon < 1))) {
    throw Error('lightStage: invalid box, alpha, draw function or horizon');
  }
  const a = ctx.globalAlpha * alpha;
  if (a === 0) return;
  ctx.save();
  try {
    ctx.translate(x, y); ctx.globalAlpha = a;
    const bounds = new Path2D(); bounds.roundRect(0, 0, w, h, Math.min(radius, w / 2, h / 2));
    ctx.clip(bounds);
    ctx.fillStyle = ramp(ctx, 0, 0, w * .7, h, ['#ffffff', '#edf4fe', '#d8e6f7']);
    ctx.fillRect(0, 0, w, h);
    if (horizon !== null) {
      const top = h * horizon;
      ctx.fillStyle = ramp(ctx, 0, top, 0, h, ['#d6e4f6', '#ecf2fb']);
      ctx.fillRect(0, top, w, h - top);
      ctx.fillStyle = '#c2d4e9'; ctx.fillRect(0, top, w, Math.min(2, h * .005));
    }
    draw(ctx, { w, h, a, colors: artColors });
  } finally { ctx.restore(); }
}
