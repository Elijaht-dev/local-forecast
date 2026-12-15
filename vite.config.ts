import { defineConfig } from "vite";

export default defineConfig({
  define: { "process.env.NODE_ENV": JSON.stringify("production") },
  build: {
    outDir: "custom_components/local_forecast/frontend",
    emptyOutDir: true,
    target: "es2022",
    lib: { entry: { "forecast-lab": "src/lab.ts", "local-forecast-card": "src/card.ts" }, formats: ["es"], fileName: (_, name) => `${name}.js` },
    minify: "esbuild",
    rollupOptions: { output: { chunkFileNames: "shared-[hash].js" } },
  },
});
