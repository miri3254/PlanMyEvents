const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('start', {
  findPrevious: () => ipcRenderer.invoke('find-previous'),
  pickFile: () => ipcRenderer.invoke('pick-file'),
  importFrom: (file) => ipcRenderer.invoke('import', file),
  open: () => ipcRenderer.invoke('open'),
  onFailed: (show) => ipcRenderer.on('start-failed', (_event, message) => show(message)),
});
