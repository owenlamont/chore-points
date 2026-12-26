import react from "@vitejs/plugin-react";
import { loadEnv } from "vite";
import { defineConfig } from "vitest/config";

export default defineConfig(({ mode }) => {
	const devToken = loadEnv(mode, import.meta.dirname, "DEV_").DEV_ID_TOKEN;
	return {
		plugins: [react()],
		build: { license: { fileName: "third-party-licences.txt" } },
		server: {
			proxy: {
				"/api": {
					target: "http://localhost:8787",
					headers: devToken ? { Authorization: `Bearer ${devToken}` } : {},
				},
			},
		},
		test: {
			environment: "happy-dom",
			restoreMocks: true,
			coverage: { provider: "v8", include: ["src/**"] },
		},
	};
});
