import * as maplibregl from 'maplibre-gl'
import type { Map as MLMap, StyleSpecification } from 'maplibre-gl'
import 'maplibre-gl/dist/maplibre-gl.css'
import { useEffect, useRef } from 'react'
// Bundle MapLibre's worker (and the code it imports) as its own file and tell
// MapLibre where it is; by default it looks next to its own module, which does
// not exist after bundling.
import workerUrl from 'maplibre-gl/dist/maplibre-gl-worker.mjs?worker&url'

maplibregl.setWorkerUrl(workerUrl)

// Base map: OpenFreeMap's hosted vector style (free, no key, no usage limit for
// web maps; https://openfreemap.org/quick_start/). Positron is light and grey, so
// the risk colours on top stay readable. Its labels use the Noto Sans fonts.
export const STYLE_URL = 'https://tiles.openfreemap.org/styles/positron'
export const LABEL_FONT = ['Noto Sans Bold']

// Fallback if OpenFreeMap cannot be reached: OpenStreetMap's raster tiles. The OSM
// tile server is not meant for production traffic (tile usage policy), so this is
// used only when the main style fails to load. It has no fonts, so our own map
// labels are hidden in this mode.
const FALLBACK_STYLE: StyleSpecification = {
  version: 8,
  sources: {
    osm: {
      type: 'raster',
      tiles: ['https://tile.openstreetmap.org/{z}/{x}/{y}.png'],
      tileSize: 256,
      maxzoom: 19,
      attribution: '© <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noreferrer">OpenStreetMap</a> contributors',
    },
  },
  layers: [
    { id: 'bg', type: 'background', paint: { 'background-color': '#ece6dc' } },
    { id: 'osm', type: 'raster', source: 'osm', paint: { 'raster-saturation': -0.6, 'raster-opacity': 0.85 } },
  ],
}

/** The first label layer of the base style: add area fills below it so place names stay on top. */
export function firstLabelLayer(map: MLMap): string | undefined {
  return map.getStyle().layers.find((l) => l.type === 'symbol')?.id
}

export function BaseMap({ center, zoom, onReady, className = 'map' }: { center: [number, number]; zoom: number; onReady: (m: MLMap) => void; className?: string }) {
  const el = useRef<HTMLDivElement>(null)
  useEffect(() => {
    const map = new maplibregl.Map({ container: el.current!, style: STYLE_URL, center, zoom, attributionControl: { compact: true }, cooperativeGestures: true })
    map.addControl(new maplibregl.NavigationControl({ showCompass: false }), 'top-right')
    // If the main style itself cannot be loaded (network or service down), switch
    // once to the OSM raster style. Errors after the style loaded (one missing
    // tile, say) are left alone.
    let styleLoaded = false
    let fellBack = false
    map.once('style.load', () => { styleLoaded = true })
    map.on('error', () => {
      if (styleLoaded || fellBack) return
      fellBack = true
      map.setStyle(FALLBACK_STYLE)
    })
    map.on('load', () => onReady(map))
    return () => map.remove()
    // The map is created once; callers update it through the instance.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])
  return <div ref={el} className={className} />
}
