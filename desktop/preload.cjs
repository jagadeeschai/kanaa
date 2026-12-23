// What Kanaa's page may ask of the Mac app: only the share menu, and only by a video's number.
const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('kanaaMac', {
  /** Opens the Mac's share menu at a point of the page, or at the pointer. Gives what went wrong, or null. */
  share: (id, at) => ipcRenderer.invoke('kanaa:share', id, at),
});
