import { useEffect, useState } from "react";
import { type Agent, disconnectAgent, fetchAgents } from "./api";

function formatDate(seconds: number): string {
	return new Date(seconds * 1000).toLocaleDateString();
}

export function AgentAccess() {
	const address = `${window.location.origin}/api/mcp`;
	const [agents, setAgents] = useState<Agent[]>([]);
	const [message, setMessage] = useState("");
	const [busy, setBusy] = useState(false);

	useEffect(() => {
		let current = true;
		fetchAgents()
			.then((loaded) => current && setAgents(loaded))
			.catch(() => current && setMessage("Couldn't load connected agents."));
		return () => {
			current = false;
		};
	}, []);

	async function copy() {
		try {
			await navigator.clipboard.writeText(address);
			setMessage("Address copied.");
		} catch {
			setMessage("Couldn't copy the address. Select and copy it manually.");
		}
	}

	async function disconnect(agent: Agent) {
		if (!window.confirm(`Disconnect “${agent.name}”?`)) return;
		setBusy(true);
		setMessage("");
		try {
			await disconnectAgent(agent.id);
			setAgents((previous) => previous.filter(({ id }) => id !== agent.id));
		} catch {
			setMessage("Couldn't disconnect the agent.");
		} finally {
			setBusy(false);
		}
	}

	return (
		<section className="agent-access">
			<h2>Agent access</h2>
			<p>
				Add this address to Claude or Codex, then sign in when your browser
				opens.
			</p>
			<label>
				MCP address
				<input readOnly value={address} />
			</label>
			<button type="button" className="secondary" onClick={() => void copy()}>
				Copy address
			</button>
			<p role="status">{message}</p>
			{agents.length > 0 && (
				<ul>
					{agents.map((agent) => (
						<li key={agent.id}>
							<strong>{agent.name}</strong>
							<span>
								{`Signed in ${formatDate(agent.signedInAt)} · Expires ${formatDate(agent.expiresAt)}`}
							</span>
							<button
								type="button"
								className="secondary"
								aria-label={`Disconnect ${agent.name}`}
								disabled={busy}
								onClick={() => void disconnect(agent)}
							>
								Disconnect
							</button>
						</li>
					))}
				</ul>
			)}
		</section>
	);
}
