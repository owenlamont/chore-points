import { useEffect, useState } from "react";
import { AdminScreen } from "./AdminScreen";
import { ApiError, fetchCurrentUser, type User } from "./api";

type Session =
	| { state: "loading" }
	| { state: "signed-in"; user: User }
	| { state: "refused" }
	| { state: "failed" };

function describe(session: Session): string {
	switch (session.state) {
		case "loading":
			return "Loading…";
		case "signed-in":
			return `Signed in as ${session.user.displayName}`;
		case "refused":
			return "This account isn't set up here. Ask an admin to add you.";
		case "failed":
			return "Couldn't load your account. Reload the page to sign in again.";
	}
}

export function App() {
	const [session, setSession] = useState<Session>({ state: "loading" });

	useEffect(() => {
		let current = true;
		fetchCurrentUser()
			.then((user) => current && setSession({ state: "signed-in", user }))
			.catch((error: unknown) => {
				const refused = error instanceof ApiError && error.status === 403;
				return current && setSession({ state: refused ? "refused" : "failed" });
			});
		return () => {
			current = false;
		};
	}, []);

	return (
		<main>
			<h1>Chore Points</h1>
			<p>{describe(session)}</p>
			{session.state === "signed-in" && session.user.role === "admin" && (
				<AdminScreen />
			)}
		</main>
	);
}
