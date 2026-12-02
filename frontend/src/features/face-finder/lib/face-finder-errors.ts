import type { AppError } from "@/lib/errors"

export const FACE_FINDER_LOAD_FAILED: AppError = {
  code: "FACE_FINDER_LOAD_FAILED",
  message: "The face finder in this page could not load its engine or its face model.",
  action: "Reload the page and press Start again. The reading from the local server carries on either way.",
}

export const FACE_FINDER_FAILED: AppError = {
  code: "FACE_FINDER_FAILED",
  message: "The face finder in this page stopped on a frame it could not read.",
  action: "Press Start again. The reading from the local server carries on either way.",
}
