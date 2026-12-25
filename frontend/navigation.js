export function setupNavigation() {
  const tools = document.getElementById('design-tools');
  const left = document.querySelector('[data-nav-scroll="left"]');
  const right = document.querySelector('[data-nav-scroll="right"]');

  // Keep focus on the arrow when it reaches the end of the list.
  function update() {
    left.setAttribute('aria-disabled', String(tools.scrollLeft <= 1));
    right.setAttribute('aria-disabled', String(tools.scrollLeft + tools.clientWidth >= tools.scrollWidth - 1));
  }

  for (const button of [left, right]) {
    button.onclick = () => {
      if (button.getAttribute('aria-disabled') === 'true') return;
      tools.scrollLeft += button === left ? -tools.clientWidth : tools.clientWidth;
      update();
    };
  }
  // Browsers may leave a partially visible button clipped when tabbing.
  tools.addEventListener('focusin', event => {
    if (tools.scrollWidth <= tools.clientWidth) return;
    const bar = tools.getBoundingClientRect();
    const item = event.target.getBoundingClientRect();
    if (item.left < bar.left) tools.scrollLeft -= Math.ceil(bar.left - item.left);
    else if (item.right > bar.right) tools.scrollLeft += Math.ceil(item.right - bar.right);
    update();
  });
  tools.addEventListener('scroll', update);
  new ResizeObserver(update).observe(tools);
  update();
}
