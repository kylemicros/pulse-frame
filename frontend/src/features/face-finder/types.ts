import type { PatchName, Point } from "@/lib/socket/messages"

export type Rgb = readonly [number, number, number]

export type SkinRegion = {
  mean: Rgb
  outline: Point[]
}

export type SkinRegions = Record<PatchName, SkinRegion | null>

export type SkinRegionsDetail = {
  regions: SkinRegions
  captureMs: number
  moving: boolean
}

export type Landmark = {
  x: number
  y: number
}
