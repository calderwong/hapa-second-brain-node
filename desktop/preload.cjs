const { contextBridge } = require('electron');

contextBridge.exposeInMainWorld('hapaSecondBrainDesktop', {
  desktop: true,
  shell: 'electron',
});
