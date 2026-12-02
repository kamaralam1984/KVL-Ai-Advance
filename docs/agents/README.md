# AI Agent Builder: guide

**AI Agents** (sidebar) is where you set who the AI caller is and how it behaves. Every call uses a published, immutable version. Drafts never reach callers.

## Workflow

1. **New agent.** You get a draft with safe defaults.
2. **Configure** in the tabs:
   - **Identity:** name callers hear, business, role, objective, and the **AI disclosure**. The disclosure is required and must say the caller is talking to an AI.
   - **Instructions:** opening, flow, question strategy, information to gather, closing, boundaries, what to do when unsure, and optional advanced notes. Advanced notes cannot override platform rules.
   - **Personality:** fixed, reviewed options, each mapped to a known instruction.
   - **Language:** English, Hindi, or Hinglish, and whether to follow the caller's language.
   - **Stages:** a guide, not a script.
   - **Goals & data:** sensitive data such as cards, OTPs, passwords and IDs is blocked.
   - **Knowledge:** active AI Brain collections and what to do when there is no answer.
   - **Tools:** none exist yet, and the builder says so.
   - **Policy & handoff:** call limits, topics, and when to end and flag a call for follow-up.
3. **Save draft.** Saving is explicit and revision-checked. If someone else saved first, you get a conflict message and your edits stay on screen.
4. **Validate.** Results are _passed_, _warnings_ or _blocked_. Blocked checks must be fixed. Conflict detection is partial, so review instructions yourself.
5. **Preview.** Shows the assembled system prompt and the knowledge passages a sample question retrieves. With an Anthropic key it also generates one sample reply. It never places a call.
6. **Publish.** Needs `agents.publish`; any warnings must be acknowledged. New calls use the new version. Calls already in progress keep theirs.
7. **Versions:** diff any version against the draft. **Roll back** creates a new version from an old one.
8. **Use it:** choose the agent in **Voice → AI test call**.

## Platform rules that cannot be switched off

AI disclosure first, opt-out and do-not-call handling, consent checks, no claiming to be human, no fake transfers. Handoff ends the call politely and flags it on the lead (`call.handoff_requested`). Live transfer arrives with the call-center phase.
