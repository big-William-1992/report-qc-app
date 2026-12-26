/**
 * 星衍AI放射质控 · 交互微动效
 *
 * 点击抖动（jitter）：
 *   参考稿的签名动作——按下可交互控件时，控件轻微横向抖一下，给出「实体按键被按下」的触感。
 *   用 document 上的单一委托监听实现，覆盖所有按钮/导航格/胶囊按钮/标签/卡片操作，
 *   无需在每个 onclick 里各写一遍（「单一实现」原则）。
 *
 * 设计约束：
 *   - 只加 class，不写内联 transform，避免与组件自身的 transform（如胶囊 hover）打架。
 *   - 尊重 prefers-reduced-motion：用户开了「减少动态效果」时不抖。
 *   - 同一个元素快速连点不叠加动画：先移除再强制回流再加，保证每次都重新播放。
 *   - 不吞掉原事件：只观察，不 preventDefault / stopPropagation。
 */

// 命中即抖动的可交互选择器（按钮、导航格、胶囊按钮、标签页、严重度筛选、卡片操作）
const JITTER_SELECTOR = [
  'button',
  '.nav-cell',
  '.cap-btn',
  '.qctab',
  '.sev-filter',
  '.card-header-action',
  '.btn',
  '.topbar-btn',
].join(',');

const JITTER_CLASS = 'is-jittering';

function _prefersReducedMotion() {
  try {
    return window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  } catch (e) {
    return false; // silent-except-ok: matchMedia 缺失时按「允许动画」处理，无害
  }
}

/**
 * 给某个元素播放一次抖动。元素上带 data-no-jitter 时跳过
 * （例如禁用态、纯文本标签、会带动画的自绘控件）。
 */
function jitterEl(el) {
  if (!el || el.dataset && el.dataset.noJitter !== undefined) return;
  if (el.disabled || el.getAttribute('aria-disabled') === 'true') return;
  if (_prefersReducedMotion()) return;
  el.classList.remove(JITTER_CLASS);
  // 强制回流，确保动画重放（同一元素连点也每次都能抖）
  void el.offsetWidth;
  el.classList.add(JITTER_CLASS);
}

// 全局委托：捕获阶段监听，保证即使子元素 stopPropagation 也能抖到最近的控件
document.addEventListener(
  'pointerdown',
  (e) => {
    const target = e.target instanceof Element ? e.target.closest(JITTER_SELECTOR) : null;
    if (target) jitterEl(target);
  },
  true
);

// 动画结束移除 class，避免残留（防止某些渲染器把 animation 属性一直挂住）
document.addEventListener(
  'animationend',
  (e) => {
    if (e.animationName === 'uiJitter' && e.target instanceof Element) {
      e.target.classList.remove(JITTER_CLASS);
    }
  },
  true
);

export { jitterEl, JITTER_CLASS };
Object.assign(window, { jitterEl });
