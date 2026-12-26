import react from "@vitejs/plugin-react";
import { loadEnv } from "vite";
import { defineConfig } from "vitest/config";

export default defineConfig(({ mode }) => ({
	plugins: [react()],
	server: {
		proxy: {
			"/api": {
				target: "http://localhost:8787",
				headers: {
					"Cf-Access-Jwt-Assertion":
						loadEnv(mode, import.meta.dirname, "DEV_").DEV_ACCESS_TOKEN ?? "",
				},
			},
		},
	},
	test: {
		environment: "happy-dom",
		restoreMocks: true,
		coverage: { provider: "v8", include: ["src/**"] },
	},
}));
