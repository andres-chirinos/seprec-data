/**
 * Shared progressive-enhancement helpers following Modern Web Guidance:
 * - Single-row navbar with ResizeObserver popover synchronization
 * - Native <dialog> light-dismiss fallback & returnValue cleanup
 * - Sortable table (invoker commands + guarded click fallback + moveBefore)
 * - Single-row focusgroup tabs with hidden="until-found" & beforematch sync
 */

export function initResponsiveNavbar(): void {
  const header = document.querySelector<HTMLElement>('.site-header');
  const inner = header?.querySelector<HTMLElement>('.header-inner');
  const menu = header?.querySelector<HTMLElement>('#site-menu');
  if (!header || !inner || !menu) return;

  let lastCollapsedWidth = 0;

  const measure = () => {
    const wasPopoverOpen =
      menu.hasAttribute('popover') &&
      (() => {
        try {
          return menu.matches(':popover-open');
        } catch {
          return false;
        }
      })();

    header.classList.add('is-measuring');
    header.classList.add('is-wide');
    const fitsInline = inner.scrollWidth <= inner.clientWidth + 1;

    if (fitsInline) {
      menu.removeAttribute('popover');
      lastCollapsedWidth = 0;
    } else {
      header.classList.remove('is-wide');
      menu.setAttribute('popover', 'auto');
      lastCollapsedWidth = header.getBoundingClientRect().width;
      if (wasPopoverOpen && 'showPopover' in menu) {
        try {
          (menu as HTMLElement & { showPopover: () => void }).showPopover();
        } catch {
          /* ignore if already open */
        }
      }
    }

    requestAnimationFrame(() => header.classList.remove('is-measuring'));
  };

  measure();

  if ('ResizeObserver' in window) {
    const ro = new ResizeObserver(() => {
      if (header.classList.contains('is-wide')) {
        measure();
      } else {
        const w = header.getBoundingClientRect().width;
        if (w > lastCollapsedWidth + 2) {
          measure();
        }
      }
    });
    ro.observe(header);
    ro.observe(menu);
  }
}

export function initDialogs(): void {
  const dialogs = document.querySelectorAll<HTMLDialogElement>('dialog');

  // Guarded pointer-bounds light-dismiss fallback when closedby is unsupported
  const supportsClosedBy = 'closedBy' in HTMLDialogElement.prototype;

  for (const dialog of dialogs) {
    dialog.addEventListener('close', () => {
      dialog.returnValue = '';
    });

    if (!supportsClosedBy && dialog.getAttribute('closedby') === 'any') {
      let pressedOutside = false;
      const isOutside = (e: PointerEvent) => {
        const r = dialog.getBoundingClientRect();
        return e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom;
      };
      dialog.addEventListener('pointerdown', (e) => {
        pressedOutside = isOutside(e);
      });
      dialog.addEventListener('pointerup', (e) => {
        if (pressedOutside && isOutside(e)) dialog.close();
      });
    }
  }

  // Fallback click binding for command="show-modal" / command="close" ONLY when native support is missing
  if (!('commandForElement' in HTMLButtonElement.prototype)) {
    for (const btn of document.querySelectorAll<HTMLButtonElement>('button[command="show-modal"][commandfor]')) {
      btn.addEventListener('click', () => {
        const id = btn.getAttribute('commandfor');
        const target = id ? document.getElementById(id) : null;
        if (target instanceof HTMLDialogElement && !target.open) {
          target.showModal();
        }
      });
    }
    for (const btn of document.querySelectorAll<HTMLButtonElement>('button[command="close"][commandfor]')) {
      btn.addEventListener('click', () => {
        const id = btn.getAttribute('commandfor');
        const target = id ? document.getElementById(id) : null;
        if (target instanceof HTMLDialogElement && target.open) {
          target.close();
        }
      });
    }
  }
}

const collator = new Intl.Collator('es', { numeric: true, sensitivity: 'base' });

export function bindTableSortCommands(
  table: HTMLTableElement,
  onSort: (
    button: HTMLButtonElement,
    th: HTMLTableCellElement,
    direction: 'ascending' | 'descending',
  ) => void,
): void {
  if (!table.tHead) return;

  const handleSort = (button: HTMLButtonElement) => {
    const th = button.closest('th');
    if (!th || !table.tHead) return;
    const direction: 'ascending' | 'descending' =
      th.getAttribute('aria-sort') === 'ascending' ? 'descending' : 'ascending';

    for (const header of Array.from(table.tHead.rows[0].cells)) {
      header.removeAttribute('aria-sort');
    }
    th.setAttribute('aria-sort', direction);
    onSort(button, th, direction);
  };

  table.addEventListener('command', (event: Event) => {
    const cmdEvent = event as Event & { command?: string; source?: Element | null };
    if (cmdEvent.command === '--sort' && cmdEvent.source instanceof HTMLButtonElement) {
      handleSort(cmdEvent.source);
    }
  });

  // Guarded fallback so supporting browsers never double-sort
  if (!('commandForElement' in HTMLButtonElement.prototype)) {
    for (const btn of table.tHead.querySelectorAll<HTMLButtonElement>('button[command="--sort"]')) {
      btn.addEventListener('click', () => handleSort(btn));
    }
  }
}

export function enhanceSortableTable(table: HTMLTableElement, statusEl: HTMLElement | null): void {
  const tbody = table.tBodies[0];
  if (!tbody || !table.tHead) return;

  bindTableSortCommands(table, (button, th, direction) => {
    const colIndex = th.cellIndex;
    const type = th.dataset.type || 'text';
    const factor = direction === 'ascending' ? 1 : -1;

    const rows = Array.from(tbody.rows);
    const keyed = rows.map((row) => {
      const cell = row.cells[colIndex];
      const raw = cell?.dataset.value ?? cell?.textContent?.trim() ?? '';
      return { row, raw };
    });

    keyed.sort((a, b) => {
      if (type === 'number') {
        const na = Number(a.raw);
        const nb = Number(b.raw);
        const va = Number.isFinite(na) ? na : -Infinity;
        const vb = Number.isFinite(nb) ? nb : -Infinity;
        return factor * (va - vb);
      }
      return factor * collator.compare(a.raw, b.raw);
    });

    const move = (row: HTMLTableRowElement) => {
      if (
        'moveBefore' in tbody &&
        typeof (tbody as HTMLTableSectionElement & { moveBefore?: (node: Node, ref: Node | null) => void }).moveBefore === 'function'
      ) {
        (tbody as HTMLTableSectionElement & { moveBefore: (node: Node, ref: Node | null) => void }).moveBefore(row, null);
      } else {
        tbody.append(row);
      }
    };

    for (const item of keyed) {
      move(item.row);
    }

    if (statusEl) {
      const label = button.textContent?.trim() || 'columna';
      const dirText = direction === 'ascending' ? 'ascendente' : 'descendente';
      const rowWord = keyed.length === 1 ? 'fila' : 'filas';
      statusEl.textContent = `Ordenado por ${label}, orden ${dirText}, ${keyed.length} ${rowWord}.`;
    }
  });
}

export function enhanceTabs(container: HTMLElement): void {
  const tablist = container.querySelector<HTMLElement>('[focusgroup], [role="tablist"]');
  if (!tablist) return;
  const tabs = Array.from(tablist.querySelectorAll<HTMLButtonElement>('button'));
  const panels = Array.from(container.querySelectorAll<HTMLElement>('[role="tabpanel"]'));
  if (tabs.length === 0 || panels.length === 0) return;

  // Ensure accessible roles when focusgroup is not natively supported
  if (!Object.hasOwn(HTMLElement.prototype, 'focusGroup')) {
    tablist.setAttribute('role', 'tablist');
    for (const tab of tabs) tab.setAttribute('role', 'tab');
  }

  // Enforce initial roving tabIndex (0 active, -1 inactive)
  for (const tab of tabs) {
    tab.tabIndex = tab.getAttribute('aria-selected') === 'true' ? 0 : -1;
  }

  const activate = (selected: HTMLButtonElement, moveFocus = false) => {
    const selectedIdx = tabs.indexOf(selected);
    tabs.forEach((tab, idx) => {
      const isSelected = idx === selectedIdx;
      tab.setAttribute('aria-selected', String(isSelected));
      tab.toggleAttribute('focusgroupstart', isSelected);
      tab.tabIndex = isSelected ? 0 : -1;
    });

    panels.forEach((panel, idx) => {
      const isSelected = idx === selectedIdx;
      if (isSelected) {
        panel.removeAttribute('hidden');
        panel.setAttribute('tabindex', '0');
      } else {
        panel.setAttribute('hidden', 'until-found');
        panel.removeAttribute('tabindex');
      }
    });

    if (moveFocus) selected.focus();
    selected.scrollIntoView({ block: 'nearest', inline: 'nearest' });
  };

  for (const tab of tabs) {
    tab.addEventListener('click', () => activate(tab, false));
  }

  tablist.addEventListener('keydown', (e: KeyboardEvent) => {
    if (e.key !== 'ArrowRight' && e.key !== 'ArrowLeft' && e.key !== 'Home' && e.key !== 'End') return;
    const current = document.activeElement as HTMLButtonElement | null;
    const idx = current ? tabs.indexOf(current) : -1;
    if (idx < 0) return;
    e.preventDefault();
    let next = idx;
    if (e.key === 'ArrowRight') next = (idx + 1) % tabs.length;
    if (e.key === 'ArrowLeft') next = (idx - 1 + tabs.length) % tabs.length;
    if (e.key === 'Home') next = 0;
    if (e.key === 'End') next = tabs.length - 1;
    activate(tabs[next], true);
  });

  panels.forEach((panel, idx) => {
    panel.addEventListener('beforematch', () => {
      if (tabs[idx]) activate(tabs[idx], false);
    });
  });
}

export function formatNumberEs(value: number): string {
  if (!Number.isFinite(value)) return '0';
  return new Intl.NumberFormat('es-BO').format(value);
}

/** Fold Spanish diacritics so unaccented searches match accented text. */
export function normalizeSearchText(value: string): string {
  return value.normalize('NFD').replace(/\p{Diacritic}/gu, '').toLowerCase();
}

export function setTextElement(
  parent: HTMLElement,
  tag: keyof HTMLElementTagNameMap,
  text: string,
  className?: string,
): HTMLElement {
  const el = document.createElement(tag);
  el.textContent = text;
  if (className) el.className = className;
  parent.appendChild(el);
  return el;
}

export function initGlobalShell(): void {
  initResponsiveNavbar();
  initDialogs();
  for (const tabRoot of document.querySelectorAll<HTMLElement>('.tabs')) {
    enhanceTabs(tabRoot);
  }
}
