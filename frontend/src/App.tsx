import { useCallback, useEffect, useState } from "react";
import { AdminScreen } from "./AdminScreen";
import {
	ApiError,
	clearToken,
	fetchCurrentUser,
	readToken,
	sessionEvents,
	storeToken,
	type User,
} from "./api";
import { ConnectScreen } from "./ConnectScreen";
import { GoogleSignIn } from "./GoogleSignIn";
import { MemberScreen } from "./MemberScreen";

type Session =
	| { state: "loading" }
	| { state: "signed-in"; user: User }
	| { state: "signed-out" }
	| { state: "refused" }
	| { state: "failed" };

function describe(session: Session): string {
	switch (session.state) {
		case "loading":
			return "Loading…";
		case "signed-in":
			return `Signed in as ${session.user.displayName}`;
		case "signed-out":
			return window.location.pathname === "/connect"
				? "Sign in as an admin to connect an agent."
				: "Sign in to see your chores.";
		case "refused":
			return "This account isn't set up here. Ask an admin to add you, or use another account.";
		case "failed":
			return "Couldn't load your account. Reload the page to try again.";
	}
}

function sessionAfter(error: unknown): Session {
	const status = error instanceof ApiError ? error.status : null;
	switch (status) {
		case 401:
			return { state: "signed-out" };
		case 403:
			return { state: "refused" };
		default:
			return { state: "failed" };
	}
}

function HomeScreen({ role }: Pick<User, "role">) {
	const isConnecting = window.location.pathname === "/connect";
	if (role === "admin") {
		return isConnecting ? <ConnectScreen /> : <AdminScreen />;
	}
	return isConnecting ? (
		<p role="alert">Only an admin can connect an agent.</p>
	) : (
		<MemberScreen />
	);
}

export function App() {
	const [token, setToken] = useState(readToken);
	const [session, setSession] = useState<Session>({ state: "loading" });

	// biome-ignore lint/correctness/useExhaustiveDependencies: a new token means a new session
	useEffect(() => {
		let current = true;
		fetchCurrentUser()
			.then((user) => current && setSession({ state: "signed-in", user }))
			.catch((error: unknown) => current && setSession(sessionAfter(error)));
		return () => {
			current = false;
		};
	}, [token]);

	useEffect(() => {
		const showSignIn = () => setSession({ state: "signed-out" });
		sessionEvents.addEventListener("signed-out", showSignIn);
		return () => sessionEvents.removeEventListener("signed-out", showSignIn);
	}, []);

	const signIn = useCallback((newToken: string) => {
		storeToken(newToken);
		setToken(newToken);
	}, []);

	function signOut() {
		clearToken();
		setToken(null);
	}

	return (
		<main>
			<h1>Chore Points</h1>
			<p>{describe(session)}</p>
			{session.state === "signed-in" && (
				<button type="button" onClick={signOut}>
					Sign out
				</button>
			)}
			{session.state === "signed-in" && <HomeScreen role={session.user.role} />}
			{(session.state === "signed-out" || session.state === "refused") && (
				<GoogleSignIn onToken={signIn} />
			)}
			<footer>
				<a href="/privacy">Privacy</a>
				<a href="/third-party-licences.txt">Third-party licences</a>
			</footer>
		</main>
	);
}
