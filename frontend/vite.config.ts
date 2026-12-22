import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

// The dev server is pinned to port 5173 as required by the project contract.
// The API base URL is configured with VITE_API_BASE_URL (see .env.example).
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    strictPort: true,
  },
  preview: {
    port: 4173,
  },
});
