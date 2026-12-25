/**
 * Offline-first Observable Plot & d3-geo visualization renderers.
 * Strictly uses the editorial civic-data palette (#1D4E6E, #B84A39, #C27D2C, #5A626A, #EBF2F6).
 */

import * as Plot from '@observablehq/plot';
import { geoCentroid } from 'd3-geo';
import boliviaGeoJsonRaw from '../data/bolivia-departamentos.geojson?raw';

const boliviaGeoJson = JSON.parse(boliviaGeoJsonRaw);

export const PALETTE = {
  navy: '#1D4E6E',
  navySoft: '#EBF2F6',
  navyLow: '#BDD2E0',
  navyMid: '#7FA4BC',
  terracotta: '#B84A39',
  ochre: '#C27D2C',
  slate: '#5A626A',
  ink: '#1A1D20',
  border: '#E4E2DC',
  mapEmpty: '#F2F1EC',
  white: '#FFFFFF',
};

function hexToRgb(hex: string): [number, number, number] {
  const clean = hex.replace('#', '');
  const n = Number.parseInt(clean, 16);
  return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
}

function relativeLuminance(hex: string): number {
  const [r, g, b] = hexToRgb(hex).map((v) => {
    const c = v / 255;
    return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

export function contrastRatio(hexA: string, hexB: string): number {
  const l1 = relativeLuminance(hexA);
  const l2 = relativeLuminance(hexB);
  const light = Math.max(l1, l2);
  const dark = Math.min(l1, l2);
  return (light + 0.05) / (dark + 0.05);
}

/** Pick white or dark ink guaranteeing >= 4.5:1 WCAG AA contrast against any map fill hex. */
export function labelColorForFill(fillHex: string, empty = false): string {
  if (empty && contrastRatio(PALETTE.slate, fillHex) >= 4.5) {
    return PALETTE.slate;
  }
  const whiteCr = contrastRatio(PALETTE.white, fillHex);
  const inkCr = contrastRatio(PALETTE.ink, fillHex);
  if (whiteCr >= 4.5 && whiteCr >= inkCr) return PALETTE.white;
  return PALETTE.ink;
}

export interface BarDatum {
  label: string;
  value: number;
  color?: string;
  hint?: string;
}

function clearAndAppend(container: HTMLElement, node: Element): void {
  container.replaceChildren(node);
}

export function renderEmptyNotice(container: HTMLElement, message: string): void {
  const box = document.createElement('div');
  box.className = 'empty-state';
  box.textContent = message;
  clearAndAppend(container, box);
}

export function renderVerticalBars(
  container: HTMLElement,
  data: BarDatum[],
  options: { yLabel?: string; width?: number; height?: number; ariaLabel: string },
): void {
  if (!data.length) {
    renderEmptyNotice(container, 'No hay registros suficientes para graficar este periodo.');
    return;
  }
  const width = options.width ?? Math.max(300, Math.min(540, container.clientWidth || 480));
  const height = options.height ?? 240;
  const maxVal = Math.max(1, ...data.map((d) => (Number.isFinite(d.value) ? d.value : 0)));

  const plot = Plot.plot({
    width,
    height,
    marginTop: 22,
    marginRight: 18,
    marginBottom: 42,
    marginLeft: 44,
    ariaLabel: options.ariaLabel,
    style: {
      background: 'transparent',
      fontFamily: '"Inter", system-ui, sans-serif',
      fontSize: '12px',
      color: PALETTE.ink,
      overflow: 'visible',
    },
    x: {
      label: null,
      tickSize: 0,
      padding: 0.42,
    },
    y: {
      label: options.yLabel ?? null,
      domain: [0, maxVal <= 3 ? maxVal + 1 : Math.ceil(maxVal * 1.15)],
      ticks: maxVal <= 4 ? maxVal + 1 : 5,
      tickFormat: (d: number) => (Number.isInteger(d) ? String(d) : ''),
      grid: true,
    },
    marks: [
      Plot.barY(data, {
        x: 'label',
        y: 'value',
        fill: (d: BarDatum) => d.color ?? PALETTE.navy,
        inset: 1,
      }),
      Plot.text(data, {
        x: 'label',
        y: 'value',
        text: (d: BarDatum) => new Intl.NumberFormat('es-BO').format(d.value),
        dy: -8,
        fill: PALETTE.ink,
        fontWeight: 600,
      }),
      Plot.ruleY([0], { stroke: PALETTE.border }),
    ],
  });

  clearAndAppend(container, plot);
}

export function renderHorizontalBars(
  container: HTMLElement,
  data: BarDatum[],
  options: { width?: number; height?: number; ariaLabel: string; marginLeft?: number },
): void {
  if (!data.length) {
    renderEmptyNotice(container, 'No existen registros disponibles para mostrar.');
    return;
  }
  const width = options.width ?? Math.max(280, Math.min(540, container.clientWidth || 480));
  const rowHeight = 42;
  const height = options.height ?? Math.max(170, data.length * rowHeight + 44);
  const maxVal = Math.max(1, ...data.map((d) => (Number.isFinite(d.value) ? d.value : 0)));
  const isNarrow = width < 400;
  const leftMargin = isNarrow ? Math.min(options.marginLeft ?? 148, 128) : (options.marginLeft ?? 148);
  const fmtAxis = (d: number) => {
    if (d === 0) return '0';
    if (maxVal >= 10000) return `${new Intl.NumberFormat('es-BO', { maximumFractionDigits: 0 }).format(d / 1000)} mil`;
    return new Intl.NumberFormat('es-BO').format(d);
  };

  const plot = Plot.plot({
    width,
    height,
    marginTop: 12,
    marginRight: isNarrow ? 54 : 62,
    marginBottom: 30,
    marginLeft: leftMargin,
    ariaLabel: options.ariaLabel,
    style: {
      background: 'transparent',
      fontFamily: '"Inter", system-ui, sans-serif',
      fontSize: isNarrow ? '11px' : '12px',
      color: PALETTE.ink,
    },
    x: {
      label: null,
      domain: [0, maxVal * 1.24],
      ticks: maxVal <= 5 ? maxVal : (isNarrow ? 3 : 4),
      grid: true,
      tickFormat: fmtAxis,
    },
    y: {
      label: null,
      tickSize: 0,
      padding: 0.36,
      domain: data.map((d) => d.label),
      tickFormat: (label: string) =>
        isNarrow && label === 'Convocatorias y avisos' ? 'Convocatorias' : label,
    },
    marks: [
      Plot.barX(data, {
        x: 'value',
        y: 'label',
        fill: (d: BarDatum) => d.color ?? PALETTE.navy,
      }),
      Plot.text(data, {
        x: 'value',
        y: 'label',
        text: (d: BarDatum) => new Intl.NumberFormat('es-BO').format(d.value),
        dx: 6,
        textAnchor: 'start',
        fill: PALETTE.ink,
        fontWeight: 600,
      }),
      Plot.ruleX([0], { stroke: PALETTE.border }),
    ],
  });

  clearAndAppend(container, plot);
}

export interface DeptDatum {
  codigo: string;
  departamento: string;
  sigla: string;
  capital: string;
  poblacion: number;
  superficieKm2: number;
  empresas: number;
  activas: number;
  pendientes: number;
  porcentaje: number;
}

export function renderBoliviaChoropleth(
  container: HTMLElement,
  rows: DeptDatum[],
  options: {
    selectedCode?: string;
    onSelect?: (dept: DeptDatum) => void;
    width?: number;
    height?: number;
  } = {},
): void {
  if (!rows.length) {
    renderEmptyNotice(container, 'No existen registros departamentales disponibles para mostrar el mapa.');
    return;
  }

  const activeFocusCode = container.contains(document.activeElement)
    ? (document.activeElement as Element).getAttribute('data-dept-code')
    : null;

  const byCode = new Map(rows.map((r) => [r.codigo, r]));
  const maxEmp = Math.max(1, ...rows.map((r) => r.empresas));

  const fc = boliviaGeoJson as unknown as {
    type: 'FeatureCollection';
    features: Array<{
      type: 'Feature';
      id: string;
      properties: { codigo_ine: string; departamento: string; sigla: string; capital: string };
      geometry: unknown;
    }>;
  };

  const fillFor = (code: string) => {
    const stat = byCode.get(code);
    if (!stat || stat.empresas <= 0) return PALETTE.mapEmpty;
    const t = Math.min(1, stat.empresas / maxEmp);
    if (t >= 0.7) return PALETTE.navy;
    if (t >= 0.4) return PALETTE.navyMid;
    return PALETTE.navyLow;
  };

  const centroids = fc.features.map((f) => {
    const [lon, lat] = geoCentroid(f as unknown as GeoJSON.GeoPermissibleObjects);
    const stat = byCode.get(f.properties.codigo_ine);
    const empresas = stat?.empresas ?? 0;
    const fillHex = fillFor(f.properties.codigo_ine);
    return {
      codigo: f.properties.codigo_ine,
      departamento: f.properties.departamento,
      sigla: f.properties.sigla,
      empresas,
      fillHex,
      labelFill: labelColorForFill(fillHex, empresas === 0),
      lon,
      lat,
    };
  });

  const width = options.width ?? Math.max(320, Math.min(600, container.clientWidth || 540));
  const height = options.height ?? Math.round(width * 0.96);

  const plot = Plot.plot({
    width,
    height,
    margin: 12,
    ariaLabel: 'Mapa departamental de Bolivia con empresas registradas en la muestra',
    projection: {
      type: 'mercator',
      domain: fc as unknown as GeoJSON.GeoPermissibleObjects,
    },
    style: {
      background: 'transparent',
      fontFamily: '"Inter", system-ui, sans-serif',
      fontSize: '11px',
    },
    marks: [
      Plot.geo(fc.features, {
        fill: (f: { properties: { codigo_ine: string } }) => fillFor(f.properties.codigo_ine),
        stroke: (f: { properties: { codigo_ine: string } }) =>
          f.properties.codigo_ine === options.selectedCode ? PALETTE.ink : PALETTE.white,
        strokeWidth: (f: { properties: { codigo_ine: string } }) =>
          f.properties.codigo_ine === options.selectedCode ? 2.2 : 1.1,
      }),
      Plot.text(centroids.filter((d) => d.empresas === 0), {
        x: 'lon',
        y: 'lat',
        text: 'sigla',
        fill: (d: { labelFill: string }) => d.labelFill,
        fontWeight: 500,
        fontSize: 10.5,
      }),
      Plot.text(centroids.filter((d) => d.empresas > 0), {
        x: 'lon',
        y: 'lat',
        text: (d: { sigla: string; empresas: number }) => `${d.sigla} (${d.empresas})`,
        fill: (d: { labelFill: string }) => d.labelFill,
        fontWeight: 700,
        fontSize: 10.5,
      }),
    ],
  });

  // Let clicks on centroid labels pass through to the department polygon underneath
  plot.querySelectorAll<SVGGElement>('g[aria-label="text"]').forEach((g) => {
    g.style.pointerEvents = 'none';
    g.setAttribute('aria-hidden', 'true');
  });

  // Wire click & keyboard interaction on department paths without title-only tooltips
  const geoPaths = plot.querySelectorAll('g[aria-label="geo"] path');
  const paths = geoPaths.length === fc.features.length ? geoPaths : plot.querySelectorAll('path');
  if (paths.length === fc.features.length && options.onSelect) {
    paths.forEach((path, idx) => {
      const feature = fc.features[idx];
      const dept = byCode.get(feature.properties.codigo_ine);
      if (!dept) return;
      path.setAttribute('data-dept-code', feature.properties.codigo_ine);
      path.setAttribute('tabindex', '0');
      path.setAttribute('role', 'button');
      path.setAttribute(
        'aria-label',
        `${dept.departamento}: ${dept.empresas === 0 ? 'sin registros en la muestra' : `${dept.empresas} empresa${dept.empresas === 1 ? '' : 's'} en la muestra`}`,
      );
      (path as SVGPathElement).style.cursor = 'pointer';
      path.addEventListener('click', () => options.onSelect?.(dept));
      path.addEventListener('keydown', (e: KeyboardEvent) => {
        if (e.key === 'Enter' || e.key === ' ') {
          e.preventDefault();
          options.onSelect?.(dept);
        }
      });
    });
  }

  clearAndAppend(container, plot);

  if (activeFocusCode) {
    const nextFocused = Array.from(container.querySelectorAll<SVGElement>('[data-dept-code]')).find(
      (el) => el.getAttribute('data-dept-code') === activeFocusCode,
    );
    if (nextFocused && typeof nextFocused.focus === 'function') {
      nextFocused.focus({ preventScroll: true });
    }
  }
}
