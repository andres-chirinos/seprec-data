import fs from 'node:fs';
import path from 'node:path';

export interface ResumenData {
  actualizado: string;
  esMuestraParcial: boolean;
  notaCobertura: string;
  kpis: {
    publicacionesMuestra: number;
    empresasMuestra: number;
    subtiposCatalogados: number;
    arancelesPublicados: number;
    detallesDisponibles: number;
    departamentosConDatos: number;
    departamentosTotal: number;
    empresasActivas: number;
    empresasPendientes: number;
    empresasRenovadas: number;
    empresasNoRenovadas: number;
    empresasGeorreferenciadas: number;
    zonasConcentracion: number;
  };
  referenciaPortal: {
    publicacionesTotales: number;
    ultimoSemestre: number;
    ultimosSeisMeses: number;
    instrumentos: number;
    convocatorias: number;
    memorias?: number;
    balances?: number;
    subtiposInstrumentos: number;
    subtiposConvocatorias: number;
    subtiposMemorias?: number;
    subtiposBalances?: number;
  };
  porSemestre: Array<{ semestre: string; cantidad: number }>;
  porCategoria: Array<{
    codigo: string;
    categoria: string;
    cantidadMuestra: number;
    subtiposCapturados: number;
    subtiposReportados: number;
    universoObservado: number;
  }>;
  porEstadoEmpresa: Array<{ estado: string; cantidad: number }>;
  porActualizacionEmpresa: Array<{ estado: string; cantidad: number }>;
  porTipoEmpresa: Array<{ tipo: string; cantidad: number }>;
}

export interface PublicacionItem {
  id: string;
  codigo: string;
  titulo: string;
  resumen: string;
  fecha: string;
  semestre: string;
  categoriaCodigo: string;
  categoria: string;
  subtipo: string;
  matricula: string;
  matriculaAnterior: string;
  razonSocial: string;
  tieneDetalle: boolean;
  codigoAnterior: string;
  textoCompleto: string;
  tieneDocumento: boolean;
  tamanoDocumento: string;
}

export interface CatalogoItem {
  categoriaCodigo: string;
  categoria: string;
  codigo: string;
  nombre: string;
}

export interface ArancelItem {
  categoria: string;
  subtipo: string;
  monto: number | null;
  moneda: string;
}

export interface EmpresaItem {
  id: string;
  estado: string;
  nit: string;
  matricula: string;
  matriculaAnterior: string;
  razonSocial: string;
  actualizacion: string;
  tipo: string;
  mesCierre: string;
  ultimoAnio: string;
  objetoSocial: string;
  codigoIne: string;
  departamento: string;
  provincia: string;
  municipio: string;
  latitud: number | null;
  longitud: number | null;
}

export interface TerritorioItem {
  codigo: string;
  departamento: string;
  sigla: string;
  capital: string;
  poblacion: number;
  superficieKm2: number;
  empresas: number;
  activas: number;
  pendientes: number;
  georreferenciadas: number;
  porcentaje: number;
}

export interface CoordenadaCelda {
  id: string;
  latitud: number;
  longitud: number;
  codigoIne: string;
  departamento: string;
  municipio: string;
  ubicacion: string;
  empresas: number;
  activas: number;
  pendientes: number;
  porcentaje: number;
}

export interface CoordenadaPunto {
  id: string;
  razonSocial: string;
  matricula: string;
  tipo: string;
  estado: string;
  actualizacion: string;
  codigoIne: string;
  departamento: string;
  municipio: string;
  ubicacion: string;
  latitud: number;
  longitud: number;
}

export interface CoordenadasData {
  totalEmpresas: number;
  totalGeorreferenciadas: number;
  sinCoordenadas: number;
  coberturaPorcentaje: number;
  zonasConcentracion: number;
  celdas: CoordenadaCelda[];
  puntos: CoordenadaPunto[];
}

export interface DatasetItem {
  id: string;
  titulo: string;
  descripcion: string;
  archivo: string;
  formato: string;
  filas: number;
  columnas: number;
  actualizado: string;
  nota: string;
}

export function loadSyncedJson<T>(filename: string): T {
  const filePath = path.resolve(process.cwd(), 'public', 'data', filename);
  if (!fs.existsSync(filePath)) {
    throw new Error(
      `Missing synced dataset ${filePath}. Run "uv run python scripts/sync_dashboard_data.py" first.`,
    );
  }
  return JSON.parse(fs.readFileSync(filePath, 'utf-8')) as T;
}

export function fmtNum(value: number): string {
  if (!Number.isFinite(value)) return '0';
  return new Intl.NumberFormat('es-BO').format(value);
}

export function fmtCoordEs(lat: number, lon: number): string {
  if (!Number.isFinite(lat) || !Number.isFinite(lon)) return 'Sin dato';
  const latHem = lat < 0 ? 'S' : 'N';
  const lonHem = lon < 0 ? 'O' : 'E';
  const latStr = Math.abs(lat).toFixed(2).replace('.', ',');
  const lonStr = Math.abs(lon).toFixed(2).replace('.', ',');
  return `${latStr}° ${latHem} · ${lonStr}° ${lonHem}`;
}
