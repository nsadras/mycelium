**Myco is a local-first personal assistant with one ongoing conversation.** Its job is to remember what you care about, notice when something changes, and follow through on work you entrust to it. You should be able to change topics, come back days later, and pick up where you left off.

### What each product owns

| Product                                 | Responsibility                                                                                                                                                                 |
| --------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| **Verso**                               | The place to think. You explore, write, and choose which of your own words are worth keeping or sharing with Mycelium.                                                         |
| **Mycelium**                            | The record of what’s known and where it came from. It captures sources, retrieves relevant passages, and supports corrections as your understanding changes.                   |
| **Myco**                                | The relationship over time. It interprets what you’re asking, draws on relevant context, decides what is worth bringing to your attention, and brings the outcome back to you. |
| **Optional workers such as OpenWorker** | Execution of a bounded job. A worker gets a question, the context and permissions it needs, and an expected result. It reports progress, questions, and outputs through Myco.  |

### How Myco should behave

- **Keep one place to return to.** Briefs, follow-ups, and delegated results arrive in the same Myco conversation. Sources, artifacts, and job histories can open in their own views. You can always continue by replying to Myco.
- **Earn the interruption.** A scheduled brief is an invitation to speak. Outside that routine, speak up when timing matters, a result is due, or your input is needed. If you asked for something tomorrow, Myco can hold it for tomorrow.
- **Show why a connection matters.** When new information bears on an old idea, identify what you originally wondered, what changed, and why Myco thinks the two belong together. Let you inspect both sources and correct the interpretation. A quiet day can have a short brief.
- **Preserve authorship and intent.** A passing idea stays tentative. A worker’s recommendation stays attributed to the worker. Your reply is where _“maybe someday”_ can become _“yes, let’s do that.”_
- **Use context and authority deliberately.** Myco draws from the sources you’ve connected and shares only relevant context with a worker. Permission to read an email for a brief covers that purpose. Sending a reply requires authority to send it. Local inference is the default, and sending personal context to a hosted model is an explicit choice.

### Where to draw the line today

The daily brief is already a complete first expression of Myco. It brings current events and personal memory into one conversation where you can respond. Long-running delegation earns its place when you have a real task you want Myco to carry forward while you move on to something else. Myco and Mycelium can ship together while keeping these responsibilities distinct.

**Feature test:** Does this help Myco understand what matters to you, recognize the right moment to bring it up, or follow through on something you asked? If the main value is capturing a thought, maintaining reliable memory, or executing a job, that capability belongs behind Myco in the product that owns it.
