# Registro de Comercio de Bolivia — Gaceta Electrónica y Directorio SEPREC

Paquete de conocimiento abierto (**ODKN v0.4 / OKF v0.3**, `subpath: knowledge`) y explorador web editorial **100 % offline-first** que integra dos fuentes públicas del Servicio Plurinacional de Registro de Comercio (SEPREC, Ley N.º 1398):

1. **Gaceta Electrónica de Comercio** (`https://gacetadecomercio.gob.bo` → `https://servicios.seprec.gob.bo/api/`): publicaciones semestrales de actos comerciales, catálogos paramétricos de categorías/subtipos, tarifario de aranceles y manifiesto de detalle PDF bajo demanda.
2. **Directorio de Empresas SEPREC** (`seprec-empresas-api`): estado de matrícula, tipo de unidad económica, actualización anual, actividad principal y ubicación departamental normalizada hacia códigos **INE DPA (`01`–`09`)**, vinculados con la Gaceta mediante `matricula` y `matricula_anterior`.

---

## Arquitectura y mapa de directorios

```text
.
├── .gitattributes                 # LF forzado (* text=auto eol=lf) para integridad de hashes
├── .gitignore                     # Excluye .agents/, data/raw/pdfs/, checkpoints y artefactos de build
├── .github/workflows/
│   ├── extract-gaceta-semestral.yml  # Extracción semestral (cron 1 ene y 1 jul UTC + dispatch)
│   ├── deploy-pages.yml              # Build de Astro + copia de knowledge/ (.odkn/) a GitHub Pages
│   └── validate.yml                  # Validación estricta OKF/ODKN, pack/verify, pytest y build web
├── pyproject.toml / uv.lock       # Entorno Python reproducido con uv (Python >= 3.11)
├── src/seprec_data/               # CLI Python: gaceta, gaceta-detail, empresas, sync-odkn
├── scripts/
│   └── sync_dashboard_data.py     # Sincronización estrictamente de solo lectura hacia dashboard/
├── data/
│   ├── raw/pdfs/                  # Binarios PDF descargados bajo demanda (ignorado en Git)
│   └── processed/                 # CSV (UTF-8 sin BOM, LF), Parquet y reconciliation_report.json
├── knowledge/                     # Paquete ODKN v0.4 / OKF v0.3 (subpath: knowledge, < 50 MiB)
│   ├── index.md / log.md
│   ├── .odkn/                     # access/services/*.access.json (v0.4) y policy/ (v0.3)
│   ├── services/                  # gaceta-comercio-api y seprec-empresas-api (+ OpenAPI 3.1.0)
│   ├── datasets/                  # 5 datasets + Table Schema / datapackage.yaml
│   ├── classifications/           # Catálogos controlados pequeños en CSV local
│   ├── crosswalks/                # departamentos_seprec_a_ine_dpa.{md,csv}
│   ├── rules/                     # Reglas de mapeo territorial y atribución SIN_SUBTIPO
│   ├── concepts/                  # Definiciones de dominio y marco legal
│   ├── variables/                 # Índice Contract-First (odkn schema-index)
│   └── computations/              # 3 computaciones DuckDB sancionadas (all_varchar=true, LEFT JOIN)
├── dashboard/                     # Explorador editorial en Astro 5 + Observable Plot (sin CDNs)
│   ├── public/data/               # Datos saneados generados en build (ignorado en Git)
│   └── src/                       # Páginas: /, /publicaciones/, /empresas/, /territorio/, /datos/
├── example/                       # Muestra de referencia original (preservada intacta)
├── notebook/                      # Notebooks originales documentados en sources[] (preservados intactos)
└── tests/                         # Pruebas unitarias, integración y E2E (Playwright)
```

> **Nota de almacenamiento**: Los archivos tabulares de `data/processed/` residen fuera de `knowledge/` para respetar el límite operativo de **50 MiB** de `open_bundle()`, y se enlazan desde `knowledge/datasets/*.md` mediante `x-odkn.distributions[].ref` con `sha256` y `byte_size` verificados por `seprec-data sync-odkn`. Los binarios `.pdf` descargados con `gaceta-detail` se almacenan en `data/raw/pdfs/` (ignorado en Git) y nunca se publican en el repositorio.

---

## Estado real de extracción y transparencia ante Cloudflare

La API pública `servicios.seprec.gob.bo/api/` aplica actualmente protección Cloudflare con respuesta **HTTP 403** y cabecera `cf-mitigated: challenge` sobre direcciones IP de centros de datos (incluida la VM remota donde se construyó y validó este repositorio).

Por principio estricto de seguridad y cumplimiento:

- **No se resuelve, espera, clica ni evade ningún reto CAPTCHA o Turnstile.**
- El cliente HTTP (`src/seprec_data/http_client.py`) es cortés, envía `Origin: https://gacetadecomercio.gob.bo`, limita la cadencia y **falla de manera segura (*fail-closed*)** guardando checkpoint en `data/checkpoints/` y terminando con código de salida **`CHALLENGE_EXIT_CODE = 42`** al detectar HTTP 403, `cf-mitigated: challenge`, marcadores de reto o HTTP 429.
- **No existen datos fabricados.** `data/processed/` contiene exclusivamente las muestras reales verificadas capturadas antes del bloqueo y las muestras locales existentes del repositorio:
  - `gaceta_publicaciones`: **2** filas reales verificadas (`id=233224` de `2026-12-24` e `id=39241` de `2017-06-14`).
  - `gaceta_catalogos`: **6** subtipos literalmente observados (**3** de `INSTRUMENTOS` de 13 reportados y **3** de `CONVOCATORIAS Y AVISOS` de 9 reportados). Los catálogos `3` (`MEMORIAS`) y `4` (`BALANCES`) devolvieron cuerpo vacío/bloqueo y quedan pendientes de verificación.
  - `gaceta_aranceles`: **0** filas (esquema vacío materializado hasta ejecutar desde una IP autorizada).
  - `gaceta_detalle_manifest`: **1** fila de metadatos verificados (`id=233224`, sin binario PDF en disco).
  - `seprec_empresas_resumen`: **2** registros reales normalizados (sin `contactos` crudos) provenientes de `example/result_426118_439571.json` y la salida embebida de `notebook/analisis_seprec.ipynb`.
  - `departamentos_seprec_a_ine_dpa`: únicamente los códigos internos verificados localmente (`420` → La Paz `02`, `421` → Cochabamba `03`); los 7 códigos internos restantes quedan pendientes de captura en vivo.

El detalle completo de la sonda `fail-closed`, los totales de referencia observados (`233,054` publicaciones desde `2017-06-14`) y la lista de pendientes se auditan en `data/processed/reconciliation_report.json`.

---

## Ejecución del CLI (backfill completo e incremental)

Ejecute los siguientes comandos desde una red autorizada o un runner `self-hosted` sin bloqueo Cloudflare:

```bash
# Instalar entorno reproducido
uv sync --frozen

# Backfill histórico completo de Gaceta (2017-H1 a 2026-H2) + aranceles
uv run seprec-data gaceta \
  --from-semester 2017-H1 \
  --to-semester 2026-H2 \
  --overlap-days 30 \
  --include-aranceles \
  --limit 100 \
  --out-dir data/processed \
  --checkpoint data/checkpoints/gaceta.json

# Actualización incremental de un semestre cerrado (solapamiento de 30 días)
uv run seprec-data gaceta \
  --from-semester 2026-H2 \
  --to-semester 2026-H2 \
  --overlap-days 30 \
  --include-aranceles \
  --limit 100

# Descarga bajo demanda de detalle y PDFs (binarios en data/raw/pdfs/, ignorado en Git)
uv run seprec-data gaceta-detail \
  --ids 233224,39241 \
  --pdf-dir data/raw/pdfs \
  --out-dir data/processed

# Directorio de empresas (modo muestra offline o extracción en vivo acotada)
uv run seprec-data empresas --mode sample --out-dir data/processed
uv run seprec-data empresas \
  --mode live \
  --filtros "a,e,i,o,u" \
  --limit 100 \
  --max-pages 50 \
  --out-dir data/processed \
  --checkpoint data/checkpoints/empresas.json

# Validar codificación UTF-8 sin BOM / LF y recalcular sha256/byte_size en knowledge/
uv run seprec-data sync-odkn --knowledge-dir knowledge --data-dir data/processed
```

### Variable de repositorio `SEPREC_RUNNER` en GitHub Actions

El flujo `.github/workflows/extract-gaceta-semestral.yml` se ejecuta automáticamente cada **1 de enero y 1 de julio a las 06:00 UTC** (`0 6 1 1,7 *`) y admite disparo manual (`workflow_dispatch`, incluyendo los parámetros opcionales `empresas_max_pages`, `empresas_limit` y `empresas_filtros` para acotar la actualización en vivo cuando `run_empresas` esté habilitado). Utiliza:

```yaml
runs-on: ${{ fromJSON(vars.SEPREC_RUNNER || '"ubuntu-latest"') }}
```

Si los runners hospedados de GitHub reciben HTTP 403 / `cf-mitigated: challenge`, defina la variable de repositorio **`SEPREC_RUNNER`** en **Settings → Secrets and variables → Actions → Variables** con un arreglo JSON de etiquetas de un runner propio autorizado (por ejemplo `["self-hosted", "linux", "seprec"]`), sin modificar código. El valor debe ser **JSON válido** (por ejemplo `["self-hosted", "linux", "seprec"]` o `"self-hosted"` con comillas dobles), no una cadena sin comillas. Ante código de salida `42`, el workflow emite advertencia y resumen en `$GITHUB_STEP_SUMMARY`, guarda `data/checkpoints/` como artefacto por 7 días, evita cualquier commit parcial y conserva el estado de fallo visible.

---

## Validación local y pruebas

```bash
# 1. Verificar ausencia de symlinks en artefactos publicados
test -z "$(find knowledge data/processed -type l)"

# 2. Verificar idempotencia de sync-odkn y formato CSV
uv run seprec-data sync-odkn --knowledge-dir knowledge --data-dir data/processed

# 3. Validar OKF v0.3 con el validador fijado por commit y SHA-256
OKF_URL="https://raw.githubusercontent.com/andres-chirinos/odkn/a63cb2eff6d21aaf8b63097cb68f103c9e1c7167/skills/okf-generate/scripts/validate.py"
curl -fsSL "$OKF_URL" -o /tmp/okf_validate.py
echo "7f92df7d6a2118a5b7e5c388aa97de48f6ad31b942abc9e2fc7d344830661f49  /tmp/okf_validate.py" | sha256sum -c -
uv run python /tmp/okf_validate.py --strict knowledge

# 4. Validar ODKN v0.4 estrictamente (debe devolver [])
uv run odkn validate --check-crosswalk --strict --json knowledge

# 5. Comprobar índice de variables Contract-First
uv run odkn schema-index --check knowledge

# 6. Empaquetar y verificar archivo de distribución ODKN
uv run odkn pack knowledge -o /tmp/seprec-knowledge.tar.gz
uv run odkn verify --all --min-trust discovery /tmp/seprec-knowledge.tar.gz

# 7. Pruebas unitarias e integración
uv run pytest tests/test_*.py -v

# 8. Sincronizar datos de solo lectura y compilar explorador Astro 5 offline-first
uv run python scripts/sync_dashboard_data.py
npm --prefix dashboard ci
SITE_URL=https://www.andreschirinos.com BASE_PATH=/seprec-data/ npm --prefix dashboard run build
```

---

## Migración obligatoria de GitHub Pages (`gh-pages` → GitHub Actions)

Actualmente el repositorio sirve GitHub Pages desde la rama heredada `gh-pages` (`build_type: legacy`). Para activar el nuevo despliegue automático definido en `.github/workflows/deploy-pages.yml` (que compila el explorador Astro 5 y copia `knowledge/` completo —incluyendo el directorio oculto `.odkn/`— a `dashboard/dist/knowledge` junto con `.nojekyll`):

1. Abra **Settings → Pages** en `andres-chirinos/seprec-data`.
2. En **Build and deployment → Source**, cambie de **Deploy from a branch** (`gh-pages`) a **GitHub Actions**.
3. Tras el merge a `main`, el workflow `Deploy GitHub Pages` publicará tanto el explorador editorial como el paquete ODKN en el `origin` configurado por `actions/configure-pages@v5` bajo `/seprec-data/`.

---

## Registro en `andres-chirinos/datos-bo/bundles.yaml`

Bloque listo para pegar en `bundles.yaml` (actualizar `sha` con el commit de 40 caracteres hex tras el merge en `main` y cambiar `status` a `active`):

```yaml
  - id: seprec-data
    title: Registro de Comercio de Bolivia — Gaceta Electrónica y Directorio SEPREC
    repo: https://github.com/andres-chirinos/seprec-data.git
    sha: ""  # Reemplazar por el commit SHA de 40 caracteres hex tras merge en main y cambiar status a active
    subpath: knowledge
    status: pending
    max_size_mb: 50
    attributions:
      - name: Servicio Plurinacional de Registro de Comercio (SEPREC)
        role: publisher
        uri: https://gacetadecomercio.gob.bo/
      - name: Andres Chirinos
        role: curator
        uri: https://github.com/andres-chirinos/seprec-data
    notes: Paquete ODKN v0.4 / OKF v0.3 de publicaciones de la Gaceta Electrónica de Comercio (particionado semestral) y Directorio de Empresas SEPREC vinculados por matrícula y departamento INE DPA (subpath knowledge).
```

---

## Gobernanza, privacidad y frontera de confianza

- **Clasificación FIRST TLP 2.0**: `TLP:CLEAR` (información del Registro de Comercio de acceso público conforme a la Ley N.º 1398).
- **Protección de datos personales**: Aunque el registro mercantil es público, las empresas unipersonales y los registros adyacentes pueden asociarse a personas naturales. Por ello, los sidecars `.odkn/policy/` declaran `has_personal_data: true` y `allow_external_llm_context: false` donde corresponde, **excluyen teléfonos y correos electrónicos crudos del campo `contactos`** de `seprec_empresas_resumen` y de `dashboard/public/data/`, y `scripts/sync_dashboard_data.py` aplica validaciones automáticas *fail-closed* antes de materializar archivos.
- **Frontera de confianza de agentes**: Todos los conceptos generados en `knowledge/` mantienen `status: draft` y `generated: { by, at }`, **sin entradas `verified[]`**, a la espera de revisión y firma humana.
- **Explorador web público**: La interfaz en `dashboard/` sigue un estilo editorial minimalista offline-first sin exponer metadatos internos del paquete de conocimiento ni jerga técnica.
