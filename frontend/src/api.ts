export type User = {
	id: number;
	displayName: string;
	role: "admin" | "member";
};

export class ApiError extends Error {
	override name = "ApiError";
	readonly status: number;

	constructor(status: number) {
		super(`The API answered with HTTP ${status}`);
		this.status = status;
	}
}

function isUser(value: unknown): value is User {
	return (
		typeof value === "object" &&
		value !== null &&
		"id" in value &&
		typeof value.id === "number" &&
		"displayName" in value &&
		typeof value.displayName === "string" &&
		"role" in value &&
		(value.role === "admin" || value.role === "member")
	);
}

const TOKEN_KEY = "googleIdToken";

export function readToken(): string | null {
	return sessionStorage.getItem(TOKEN_KEY);
}

export function storeToken(token: string): void {
	sessionStorage.setItem(TOKEN_KEY, token);
}

export function clearToken(): void {
	sessionStorage.removeItem(TOKEN_KEY);
}

export async function fetchCurrentUser(): Promise<User> {
	const response = await fetch("/api/me", {
		headers: { Authorization: `Bearer ${readToken() ?? ""}` },
	});
	if (!response.ok) {
		throw new ApiError(response.status);
	}
	const body: unknown = await response.json();
	if (!isUser(body)) {
		throw new Error("The API returned an unexpected user");
	}
	return body;
}
