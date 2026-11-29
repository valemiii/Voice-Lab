import React from 'react';
import { createRoot } from 'react-dom/client';
import App from './App';
import './styles.css';

// Soltar un archivo fuera de una zona de importación no debe abrirlo en la ventana.
for (const type of ['dragover', 'drop'] as const) {
  window.addEventListener(type, (event) => event.preventDefault());
}

const rootElement = document.getElementById('root');

if (!rootElement) {
  throw new Error('No se encontro el contenedor principal de la aplicacion.');
}

createRoot(rootElement).render(
  <React.StrictMode>
    <App />
  </React.StrictMode>,
);
