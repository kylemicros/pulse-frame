import type { AppError } from "@/lib/errors"

export type PulseErrorCode =
  | "NOT_ENOUGH_SAMPLES"
  | "BAD_TIMESTAMPS"
  | "BAD_VALUES"
  | "BAD_SAMPLE_RATE"
  | "BAD_BAND"
  | "BAD_WINDOW"
  | "BAD_RATE"

export type PulseFailureCode = PulseErrorCode | "PULSE_MATHS_FAILED"

export class PulseError extends Error {
  readonly code: PulseErrorCode
  readonly action: string

  constructor(code: PulseErrorCode, message: string, action: string) {
    super(message)
    this.name = "PulseError"
    this.code = code
    this.action = action
  }
}

export const PULSE_MATHS_FAILED: AppError & { code: "PULSE_MATHS_FAILED" } = {
  code: "PULSE_MATHS_FAILED",
  message: "The pulse maths in this page stopped on a frame it could not work with.",
  action: "Press Start again. The reading from the local server carries on either way.",
}
