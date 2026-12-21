export type Health = { status: "ok" };

function isHealth(value: unknown): value is Health {
	return (
		typeof value === "object" &&
		value !== null &&
		"status" in value &&
		value.status === "ok"
	);
}

export async function fetchHealth(): Promise<Health> {
	const response = await fetch("/api/health");
	if (!response.ok) {
		throw new Error(`Health check failed with HTTP ${response.status}`);
	}
	const body: unknown = await response.json();
	if (!isHealth(body)) {
		throw new Error("Health check returned an unexpected body");
	}
	return body;
}
