export type AppError = {
  code: string
  message: string
  action: string
}

export function causeName(cause: unknown): string {
  return cause instanceof Error ? cause.name : typeof cause
}
