/** Sending a finished video: WhatsApp, which opens videos itself, or the Mac's share menu for everything else. */
import { useEffect, useState } from 'react';
import { requestJson } from './client';

export type SendWays = { whatsapp: boolean; share: boolean };

/** What this Mac can do. A browser has no share menu, and a phone gets neither. */
export function useSendWays(): SendWays {
  const [whatsapp, setWhatsapp] = useState(false);
  useEffect(() => {
    let here = true;
    requestJson<{ whatsapp?: boolean }>('/api/send-ways').then((found) => { if (here) setWhatsapp(found.whatsapp === true); }).catch(() => { /* Then only Show the file is offered. */ });
    return () => { here = false; };
  }, []);
  return { whatsapp, share: Boolean(window.kanaaMac) };
}

/** WhatsApp opens with the video. Nothing is sent until the person picks a chat and sends it there. */
export const openInWhatsApp = (id: number) => requestJson<{ opened: boolean }>(`/api/photos/${id}/whatsapp`, { method: 'POST' });

/** The Mac's share menu, under `from` when given, else at the pointer. */
export async function shareVideo(id: number, from?: Element) {
  const box = from?.getBoundingClientRect();
  const problem = await window.kanaaMac?.share(id, box && { x: box.left, y: box.bottom + 6 });
  if (problem) throw new Error(problem);
}
