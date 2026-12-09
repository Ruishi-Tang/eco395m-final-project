'use strict';

// Keep ISO month values and existing change handlers; render dates in English
// independently of the browser's native date-control language.
window.AtlasMonthPicker = (() => {
  const names = [
    'January',
    'February',
    'March',
    'April',
    'May',
    'June',
    'July',
    'August',
    'September',
    'October',
    'November',
    'December',
  ];
  const entries = [];
  let active = null,
    year = 2021;
  /** Return YYYY-MM for a year and a zero-based month index. */
  const iso = (y, m) => `${String(y).padStart(4, '0')}-${String(m + 1).padStart(2, '0')}`;
  /** Return year and zero-based month fields for a valid YYYY-MM value, or null. */
  const parse = (value) =>
    /^(?!0000)\d{4}-(0[1-9]|1[0-2])$/.test(value || '')
      ? { year: Number(value.slice(0, 4)), month: Number(value.slice(5, 7)) - 1 }
      : null;

  const popup = document.createElement('div');
  popup.id = 'month-picker';
  popup.className = 'month-picker';
  popup.hidden = true;
  popup.setAttribute('role', 'dialog');
  popup.innerHTML =
    '<div class="month-picker-header">' +
    '<button type="button" data-year-step="-1" aria-label="Previous year">' +
    '‹</button><input class="month-picker-year" type="number" ' +
    'aria-label="Year" inputmode="numeric" step="1">' +
    '<button type="button" data-year-step="1" aria-label="Next year">' +
    '›</button></div><div class="month-picker-grid" role="group" ' +
    'aria-label="Months"></div>';
  document.body.append(popup);
  const yearInput = popup.querySelector('input');
  const grid = popup.querySelector('.month-picker-grid');

  /** Return the inclusive year limits of the active month input. */
  function limits() {
    return { min: parse(active.input.min)?.year || 1, max: parse(active.input.max)?.year || 9999 };
  }
  /** Return whether a YYYY-MM value lies within the active input bounds. */
  function allowed(value) {
    return (
      (!parse(active.input.min) || value >= active.input.min) &&
      (!parse(active.input.max) || value <= active.input.max)
    );
  }
  /** Position the open month popup near its trigger within the viewport. */
  function position() {
    if (!active) return;
    const anchor = active.button.getBoundingClientRect(),
      box = popup.getBoundingClientRect();
    popup.style.left =
      Math.max(8, Math.min(document.documentElement.clientWidth - box.width - 8, anchor.left)) +
      'px';
    popup.style.top =
      (anchor.bottom + box.height + 8 <= innerHeight
        ? anchor.bottom + 6
        : Math.max(8, anchor.top - box.height - 6)) + 'px';
  }
  /** Close the month popup and optionally restore focus to its trigger. */
  function close(restoreFocus = false) {
    if (!active) return;
    const previous = active;
    active = null;
    popup.hidden = true;
    previous.button.setAttribute('aria-expanded', 'false');
    if (restoreFocus && !previous.button.disabled) previous.button.focus({ preventScroll: true });
  }
  /** Render the active year and optionally focus a zero-based month index. */
  function render(focusMonth = null) {
    const range = limits();
    yearInput.min = range.min;
    yearInput.max = range.max;
    yearInput.value = year;
    popup.querySelector('[data-year-step="-1"]').disabled = year <= range.min;
    popup.querySelector('[data-year-step="1"]').disabled = year >= range.max;
    grid.innerHTML = names
      .map((name, month) => {
        const value = iso(year, month),
          selected = value === active.input.value;
        return (
          `<button type="button" data-month="${month}" aria-label="${name} ${year}` +
          `" aria-pressed="${selected}" tabindex="-1" ${allowed(value) ? '' : 'disabled'}>` +
          `${name.slice(0, 3)}</button>`
        );
      })
      .join('');
    const buttons = [...grid.querySelectorAll('button:not(:disabled)')];
    const focus =
      buttons.find((button) => Number(button.dataset.month) === focusMonth) ||
      buttons.find((button) => button.getAttribute('aria-pressed') === 'true') ||
      buttons[0];
    if (focus) focus.tabIndex = 0;
    position();
    if (focus && focusMonth !== null) focus.focus({ preventScroll: true });
  }
  /** Open the picker for an input/button entry, using its value and date bounds. */
  function open(entry) {
    if (entry.input.disabled) return;
    if (active === entry) {
      close(true);
      return;
    }
    close();
    active = entry;
    const current = parse(entry.input.value) ||
      parse(entry.input.min) || { year: new Date().getFullYear(), month: 0 };
    const range = limits();
    year = Math.max(range.min, Math.min(range.max, current.year));
    popup.setAttribute('aria-label', `Choose month for ${entry.label}`);
    popup.hidden = false;
    entry.button.setAttribute('aria-expanded', 'true');
    render(current.month);
  }
  /** Copy month-input values and disabled states to their visible trigger buttons. */
  function sync() {
    entries.forEach((entry) => {
      const value = parse(entry.input.value);
      entry.value.textContent = value
        ? `${names[value.month].slice(0, 3)} ${String(value.year).padStart(4, '0')}`
        : 'Select month';
      entry.button.disabled = entry.input.disabled;
    });
    if (active && (active.input.disabled || !active.button.getClientRects().length)) close();
  }

  ['start-date', 'end-date', 'base-month'].forEach((id) => {
    const input = document.getElementById(id),
      label = document.querySelector(`label[for="${id}"]`);
    const button = document.createElement('button');
    button.type = 'button';
    button.id = `${id}-picker`;
    button.className = 'month-trigger';
    button.setAttribute('aria-haspopup', 'dialog');
    button.setAttribute('aria-expanded', 'false');
    button.setAttribute('aria-controls', popup.id);
    label.id = `${id}-field-label`;
    label.htmlFor = button.id;
    button.setAttribute('aria-labelledby', `${label.id} ${id}-value`);
    button.innerHTML =
      `<span id="${id}-value"></span><svg viewBox="0 0 20 20" aria-hidden="true">` +
      '<rect x="3" y="4" width="14" height="13" rx="2"/>' +
      '<path d="M3 8h14M6 2v4m8-4v4"/></svg>';
    const entry = { input, button, label: label.textContent, value: button.querySelector('span') };
    input.type = 'hidden';
    input.after(button);
    entries.push(entry);
    button.onclick = () => open(entry);
    button.onkeydown = (event) => {
      if (event.key === 'ArrowDown') {
        event.preventDefault();
        if (active !== entry) open(entry);
      }
    };
    input.addEventListener('change', sync);
  });

  popup.querySelectorAll('[data-year-step]').forEach(
    (button) =>
      (button.onclick = () => {
        const range = limits();
        year = Math.max(range.min, Math.min(range.max, year + Number(button.dataset.yearStep)));
        render();
      }),
  );
  yearInput.oninput = () => {
    const next = Number(yearInput.value),
      range = limits();
    if (!Number.isInteger(next) || next < range.min || next > range.max) return;
    year = next;
    render();
  };
  yearInput.onchange = () => {
    if (active) yearInput.value = year;
  };
  grid.onclick = (event) => {
    const button = event.target.closest('[data-month]');
    if (!button || button.disabled || !active) return;
    const input = active.input,
      value = iso(year, Number(button.dataset.month)),
      changed = input.value !== value;
    input.value = value;
    close(true);
    sync();
    if (changed) input.dispatchEvent(new Event('change', { bubbles: true }));
  };
  grid.onkeydown = (event) => {
    const button = event.target.closest('[data-month]');
    if (!button) return;
    const current = Number(button.dataset.month),
      offsets = { ArrowLeft: -1, ArrowRight: 1, ArrowUp: -3, ArrowDown: 3 };
    let next;
    if (event.key in offsets) next = current + offsets[event.key];
    else if (event.key === 'Home') next = 0;
    else if (event.key === 'End') next = 11;
    else if (event.key === 'PageUp' || event.key === 'PageDown') {
      event.preventDefault();
      const range = limits();
      year = Math.max(range.min, Math.min(range.max, year + (event.key === 'PageUp' ? -1 : 1)));
      render(current);
      return;
    } else return;
    event.preventDefault();
    const buttons = [...grid.querySelectorAll('button:not(:disabled)')];
    const first = Number(buttons[0]?.dataset.month),
      last = Number(buttons.at(-1)?.dataset.month);
    next = Math.max(first, Math.min(last, next));
    const target = buttons.find((item) => Number(item.dataset.month) === next);
    if (target) {
      buttons.forEach((item) => (item.tabIndex = -1));
      target.tabIndex = 0;
      target.focus();
    }
  };
  popup.addEventListener('keydown', (event) => {
    if (event.key !== 'Tab' || !active) return;
    const stops = [...popup.querySelectorAll('button,input')].filter(
      (element) => !element.disabled && element.tabIndex >= 0,
    );
    if (
      (!event.shiftKey && event.target === stops.at(-1)) ||
      (event.shiftKey && event.target === stops[0])
    ) {
      // Resume the page's tab order from the control that opened the popup.
      close(true);
    }
  });
  document.addEventListener('pointerdown', (event) => {
    if (active && !popup.contains(event.target) && !active.button.contains(event.target)) close();
  });
  document.addEventListener('focusin', (event) => {
    if (active && !popup.contains(event.target) && !active.button.contains(event.target)) close();
  });
  document.addEventListener(
    'keydown',
    (event) => {
      if (active && event.key === 'Escape') {
        event.preventDefault();
        event.stopPropagation();
        close(true);
      }
    },
    true,
  );
  document.addEventListener(
    'scroll',
    (event) => {
      if (active && !popup.contains(event.target)) close();
    },
    true,
  );
  window.addEventListener('resize', position);
  sync();
  return { sync, close };
})();
