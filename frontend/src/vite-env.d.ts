/// <reference types="vite/client" />

interface Window {
  kanaaFlush?: () => Promise<boolean>;
  /** Only in the Mac app (desktop/preload.cjs). */
  kanaaMac?: { share: (id: number, at?: { x: number; y: number }) => Promise<string | null> };
}
