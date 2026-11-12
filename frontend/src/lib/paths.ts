/** Shared, testable helpers for Windows/POSIX document paths. */

/** Last path segment ("C:\a\b.pdf" and "C:/a/b.pdf" both become "b.pdf"). */
export function fileName(path: string): string {
  return path.split(/[\\/]/).at(-1) ?? path;
}

/** Stable, order-independent identity for a duplicate-similarity pair. */
export function duplicateKey(firstPath: string, secondPath: string): string {
  return [firstPath, secondPath].sort().join("\u0000");
}
