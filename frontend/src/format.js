/** 'report.final.docx' -> 'report.final' */
export const stem = (name) => name.replace(/(?<=.)\.[^.]+$/, '')

export function size(bytes) {
  if (bytes >= 1024 * 1024) return `${(bytes / 1024 / 1024).toFixed(1)} MB`
  return `${Math.max(1, Math.round(bytes / 1024))} KB`
}

/** How much smaller, in whole percent; 0 when it is not smaller. */
export const saved = (before, after) => Math.max(0, Math.round(100 * (1 - after / before)))
