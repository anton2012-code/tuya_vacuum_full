// Tuya Vacuum Panel - iframe loader
const iframe = document.createElement('iframe');
iframe.src = '/api/tuya_vacuum_panel';
iframe.style.width = '100%';
iframe.style.height = '100%';
iframe.style.border = 'none';
iframe.style.display = 'block';
document.body.style.margin = '0';
document.body.style.height = '100%';
document.body.appendChild(iframe);