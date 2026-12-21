import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

export default defineConfig({
	plugins: [react()],
	server: {
		proxy: { "/api": "http://localhost:8787" },
	},
	test: {
		environment: "happy-dom",
		restoreMocks: true,
		coverage: { provider: "v8", include: ["src/**"] },
	},
});
