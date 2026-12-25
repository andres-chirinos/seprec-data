/// <reference path="../.astro/types.d.ts" />
/// <reference types="astro/client" />

declare module '*.geojson?raw' {
  const value: string;
  export default value;
}
