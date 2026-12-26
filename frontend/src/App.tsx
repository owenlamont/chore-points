import { useEffect, useState } from "react";
import { fetchHealth } from "./api";

type ApiState = "checking" | "up" | "down";

export function App() {
	const [apiState, setApiState] = useState<ApiState>("checking");

	useEffect(() => {
		let current = true;
		fetchHealth()
			.then(() => current && setApiState("up"))
			.catch(() => current && setApiState("down"));
		return () => {
			current = false;
		};
	}, []);

	return (
		<main>
			<h1>Chore Points</h1>
			<p>API: {apiState}</p>
			<footer>
				<a href="/third-party-licences.txt">Third-party licences</a>
			</footer>
		</main>
	);
}
