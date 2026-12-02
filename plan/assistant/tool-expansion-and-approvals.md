# Daylight assistant tool expansion and action approvals

## 1. Task and scope

Expand Daylight chat and the MCP connector to cover the existing Goals, Steps, Stages, and step checklist actions. In `/daylight`, ask the user to approve creations, deletions, and the structural changes listed below before the backend applies them. Keep reads, ordinary edits, and the existing move-step flow immediate.

Today both surfaces expose `list_projects`, `list_project_tasks`, `create_task`, and `move_task`. The chat graph sends model tool calls straight to `ToolNode`. MCP resolves the user and scope from the access token before calling the same action functions. Approvals let users review the exact target and consequences of a significant change while keeping the ordinary chat workflow fast.

Reuse business rules in `backend/app/services/project_service.py` and `backend/app/services/task_service.py`. Keep the existing REST contracts and four published tool names compatible. Use Goal, Step, and Stage in user-facing labels and retain the existing project and task terminology in code. Plan and reflection tools, bulk operations, and account management are outside this change. Step deletion still unlinks any affected Plan activities through the existing relationship.

## 2. Tool inventory and approval policy

The policy column applies to Daylight chat. MCP exposes the same tools under its existing read and write scopes. Keep MCP confirmation under the host's control.

| Tool name | Operation | Service or action | Chat policy |
| --- | --- | --- | --- |
| `list_projects` | List owned goals | Existing action | Immediate |
| `get_project` | Read a goal and its ordered stages, initial/final stages, and step counts | `get_project` and existing summary query | Immediate |
| `create_project` | Create a goal with a name and optional color | `create_project(ProjectCreate)` | Approve |
| `update_project` | Edit goal name or color and optionally designate initial/final stages | `update_project(ProjectUpdate)` | Approve if either stage role is present. Otherwise immediate. |
| `delete_project` | Delete an empty goal and its stages | `delete_project` | Approve |
| `list_project_tasks` | List steps in a goal | Existing action and 60-step response cap | Immediate |
| `get_task` | Read notes, due date/time, priority, placement, completion, and checklist | `get_task` | Immediate |
| `create_task` | Create a step, with optional notes, priority, due date/time, and stage | `create_task(TaskCreate)` | Approve |
| `update_task` | Edit title, notes, priority, due date/time, or completion | `update_task(TaskUpdate)` | Immediate |
| `move_task` | Move a step within its current goal | Existing action using `TaskUpdate(stage_id=...)` | Immediate |
| `transfer_task` | Move a step to another goal, with optional destination stage | `update_task(TaskUpdate)` | Approve |
| `delete_task` | Delete a step and its checklist items | `delete_task` | Approve |
| `add_project_stage` | Append a stage | `add_project_stage(StageCreate)` | Approve |
| `reorder_project_stages` | Set the order of every stage in a goal | `reorder_project_stages(StageOrderUpdate)` | Approve |
| `delete_project_stage` | Delete a stage and reassign its steps when required | `delete_project_stage` | Approve |
| `add_subtask` | Append a checklist item | `update_task(TaskUpdate(subtasks=...))` | Approve |
| `update_subtask` | Edit the item title or toggle completion | `update_task(TaskUpdate(subtasks=...))` | Immediate |
| `delete_subtask` | Delete one checklist item | `update_task(TaskUpdate(subtasks=...))` | Approve |

Use `update_task` for a completion-only change and `move_task` for an explicit stage selection. Existing services derive placement/completion in those paths. Keep the raw `project_id`, `stage_id`, and replacement `subtasks` fields out of the general step edit tool. Exposing those fields there would bypass transfer and checklist approval policy. The tool schemas may expose a goal or step ID to identify an existing object. The signed-in user ID always comes from the authenticated route or MCP access token.

Use these input conventions for both tool surfaces.

| Input | Contract |
| --- | --- |
| Goal selector | `project_name` or `project_id`. Require at least one. Keep required positional names on the existing tools. |
| Step selector | Goal selector plus `task_title` or `task_id`. Allow optional `current_stage` to disambiguate repeated titles. |
| Checklist selector | Step selector plus `subtask_title` or `subtask_id`. Keep the selector distinct from the replacement title. |
| Stage references | Use `stage_id` or `stage_name` within a selected goal. For reorder, accept an ordered list of stage IDs obtained from `get_project`. |
| Goal edit | Use a `changes` object with optional `name`, `color`, `initial_stage_id`, and `final_stage_id`. Reject null values. |
| Step edit | Use a `changes` object with optional `title`, `notes`, `priority`, `completed`, `due_date`, and `due_time`. Accept null only for the due fields. |
| Transfer placement | Accept the destination goal selector, optional destination stage selector, and optional `clear_stage` flag. Reject a stage selector together with `clear_stage=true`. An omitted stage selector and false or omitted flag request normal default placement. |

## 3. Implement the shared actions

1. In `backend/app/assistant/actions.py`, keep the existing four actions and add the operations in the table using the existing `*_action` naming and `(db, owner_id, ...)` arguments. Keep the existing response shapes stable. New single-object operations return `{ok: true, ...}` on success and `{ok: false, message, matches?}` for expected resolution or business-rule failures.
2. Extract the step lookup from `move_task_action`. Match names by stripped, case-insensitive comparison within an owned goal. Accept an optional explicit ID for new tools and add optional selectors to existing tools only when backward compatible. Resolve IDs through owner-scoped services and verify parent membership. If both ID and name are supplied, check that both refer to the same object. On ambiguous names, return candidate IDs, names and stages where relevant, and have the model ask which item is intended. The same rule applies to duplicate checklist titles. Never choose an arbitrary match.
3. In a new `backend/app/assistant/tool_inputs.py`, define the input models for new tools and use them at the wrapper boundary and when preparing an approval. Keep existing tool arguments as top-level named fields. Use typed sparse patch objects for updates and serialize with `exclude_unset=True`. Allow clearing a step due date or time with explicit null. Delegate due-date/time validation and completion timestamps to the existing task service. Return an actionable error for empty patches and unexpected fields. Match stage name/color limits to the persisted columns when validating new tool inputs.
4. Reuse ordinary service behavior for the following cases.
   - Goal creation sets up the default To Do, In Progress, and Completed stages. The service blocks deleting a goal that still contains steps.
   - Goal stage-role changes can swap initial/final roles and recalculate step completion. Extract the role calculation from `update_project` into a pure service helper and call it during both preview and execution. Pass explicit resolved stage IDs to the service.
   - Stage reorder requires every current stage exactly once. Stage deletion preserves at least one stage and requires a replacement stage in the same goal when steps occupy the deleted stage. It may reassign initial/final roles and recalculate completion. Extract a read-only stage-deletion calculation from `delete_project_stage` so approval previews use the same rules as execution.
   - Step creation honors the goal's initial stage by default. Reuse the service's stage lookup and fallback for the preview. If a stage is explicitly selected, validate it against the target goal. Transfer preserves the service's default placement behavior when the destination stage is omitted. Preserve explicit no-stage placement through a separate input value and send `stage_id=None` only for that case.
   - For checklist actions, read the current ordered list under the goal write lock before building the replacement. Preserve every unaffected item and ID, then send a complete replacement through `TaskUpdate`. Add appends, edit patches one item, and delete omits one item. For approvals, persist the checklist operation and item ID. Build the replacement only after validating the snapshot on apply.
5. Split protected actions into preparation and execution. In a new `backend/app/assistant/approval_actions.py`, define `prepare_action(db, owner_id, tool_name, args)` and `execute_action(db, owner_id, prepared)`. Preparation resolves IDs and validates inputs plus read-only business preconditions. Return an allowlisted action name, canonical JSON arguments, the snapshot described below, and a structured preview. Use explicit dispatch by action name. Execution reloads each target by ID, revalidates the snapshot, and calls the appropriate service. For MCP, use the same preparation and operation functions in one request without persisting a Daylight chat approval.

## 4. Make the approval durable and single-use

### Database and schemas

- Add `backend/app/models/assistant_action_approval.py` and import it in `backend/app/models/__init__.py`. Add an Alembic revision on the current head when implementing. The observed head is `5e32c8af94b1`. Confirm it with `alembic heads` before choosing `down_revision`.
- Store UUID `id`, `conversation_id` with cascade on deletion, `proposal_message_id` referencing the assistant message, `tool_name`, JSON `arguments`, JSON `snapshot`, JSON `preview`, `status`, `created_at`, `expires_at`, and nullable `resolved_at`. Use states `pending`, `applied`, `cancelled`, `expired`, and `stale`. Derive ownership by joining to the conversation. Set a 15-minute lifetime on the server. Add a partial unique index on `conversation_id` for pending rows in both PostgreSQL and SQLite and an index for loading proposals by message/conversation.
- In `backend/app/schemas/assistant.py`, add `AssistantApprovalDecision` with exactly `decision: Literal["approve", "cancel"]`. Add `AssistantActionApprovalRead` with `id`, `proposal_message_id`, `status`, `expires_at`, and `preview`. Include `approvals` on `AssistantConversationRead`, defaulting to an empty list. The preview includes `title`, labeled before/after or input fields, `consequences`, and `destructive`. Keep canonical execution arguments and snapshots internal.
- Update `backend/app/assistant/conversations.py` so `conversation_read` can serialize proposals with their conversation messages. Keep the existing save behavior for ordinary chat. Add a flush-only path for saving the chat exchange and proposal together. If creating a conversation, flush the conversation and messages before inserting the proposal. For a decision, append one server-generated user decision message and one assistant receipt in the existing order. Update `graph_state` with the matching human/assistant pair only when a provider-specific state already exists. Use the existing plain-message fallback otherwise.

### Preview and concurrency

Build the preview with server strings and validated records. Display the exact title, goal, destination or replacement stage, applicable defaults, and fields that will change. For deleting a step, show the checklist count and say that linked Plan activities remain and lose the step link. For deleting an empty goal, show that its stages are deleted. For deleting an occupied stage, show the target stage, number of steps to be moved, and any stage-role or completion changes. For reordering, show the full proposed order.

Capture a deterministic snapshot of facts on which the preview depends. Include selected IDs and names, relevant current values, stage order and role IDs, and affected step memberships and checklist IDs as applicable. Lock before re-reading these facts on approval. Compare IDs as well as counts so an exchange of two steps cannot pass the same preview. Mark the proposal stale if the operation's target, effects, or defaults have changed. Ask the user to submit a fresh request.

Use a common owner-scoped goal-row lock for goal, stage, and step mutators in `project_service.py` and `task_service.py` when using PostgreSQL. For a step transfer, lock source and destination goals in ascending ID order. Reload the task after acquiring the locks and reject/retry if its source changed while waiting. The approval executor acquires the same locks before reading its snapshot. Keep lock acquisition and domain writes inside one transaction. For SQLite, claim the approval with a write before reading the execution snapshot, then keep that transaction open through apply. Handle SQLite busy or stale-transaction errors by rolling back and reloading before retrying.

The existing service methods commit internally. Add a keyword-only `commit=True` option to `create_project`, `update_project`, `reorder_project_stages`, `add_project_stage`, `delete_project_stage`, `delete_project`, `create_task`, `update_task`, and `delete_task`. Preserve default behavior for existing callers, including error translation and relationship refreshes. In `commit=False` mode, flush before reading returned values and leave rollback to the caller. On the approval path, claim, apply, record the receipt, and commit together. Use a database savepoint for expected domain failures during apply, so the partial write can roll back before the outer transaction records a stale outcome. Unexpected failures roll back the full transaction and leave the pending approval available for retry until expiry.

### Decision API

In `backend/app/api/assistant.py`, add `POST /assistant/conversations/{conversation_id}/approvals/{approval_id}/decision`. Require `get_current_user` and `require_csrf`. Return the existing conversation response with its approvals.

1. Use an UPDATE conditional on conversation ownership, approval ID, conversation ID, pending state, and expiry to claim the action. Hold the claim inside the same transaction as execution. Use a tentative transition to `applied` for approval and `cancelled` for cancel. An apply failure rolls back the tentative transition or replaces it with a terminal stale result.
2. On cancel, append a receipt and commit. For an expired pending action, mark it expired and append a receipt without calling a domain service. For a previously resolved action, return its existing result without appending messages or executing again. Return 404 if either identifier is outside the signed-in user's conversation.
3. On approval, recheck the snapshot under the domain locks, dispatch the exact stored arguments, and record the result. Build the receipt from the service result. The endpoint accepts only a decision and never routes approval through a model. A replay after a lost response returns the originally resolved result.
4. While a nonexpired proposal is pending in a conversation, reject a new chat message for that conversation with 409 before invoking the model. Keep GET read-only and derive the displayed expired state from server time. Finalize expiry before the next chat write or decision. Use the partial unique index to arbitrate simultaneous attempts to save two proposals. Roll back the losing exchange and return 409 with instructions to reload.

For example, requesting “Create a step called Draft launch email in Launch” should return a normal conversation with an approval like the one below. The user presses Confirm and the UI POSTs `{"decision":"approve"}`. The server resolves the action by that record's ID, never by its visible title.

```json
{
  "id": "7513d31d-2d23-4916-9149-6de4687337b8",
  "proposalMessageId": "132274aa-9a57-46c6-98c2-4c17a015cdc5",
  "status": "pending",
  "expiresAt": "2026-12-02T13:45:00Z",
  "preview": {
    "title": "Create step",
    "fields": [
      {"label": "Step", "value": "Draft launch email"},
      {"label": "Goal", "value": "Launch"},
      {"label": "Stage", "value": "To Do"}
    ],
    "consequences": [],
    "destructive": false
  }
}
```

## 5. Add the gate to Daylight chat

1. In `backend/app/assistant/tools.py`, register the complete set of LangChain tools using the shared actions. Build one backend policy function that classifies the validated call as read, immediate write, or approval required. Check the executable tool name and validated arguments. Treat unknown or invalid calls as failures. Use policy tests to prevent generic update tools from accessing gated fields.
2. In `backend/app/assistant/graph.py`, replace the direct assistant-to-`ToolNode` route with a guard node. Validate every call before routing. For an unknown tool or malformed arguments, skip the batch and return a deterministic error. If every call is valid and immediate, run the existing tool node and loop back. If any call needs approval, hold the entire batch. Prepare exactly one protected action when it is the only write in the batch. For a mixed batch that contains several writes including a protected write, return tool results indicating that no calls in that batch ran and ask the user to request one change at a time. Update the system prompt to request one write per model batch and to gather required detail before proposing a write.
3. Extend graph state with an optional prepared proposal. On a proposal or a rejected batch, add a `ToolMessage` for each original call using the corresponding tool call ID, then end the graph run with a deterministic assistant message. This keeps the persisted LangChain history valid for later provider requests. Keep the original AI tool-call message, including Gemini response metadata. A prepared result says the action is waiting for approval. A skipped call says it did not run. Never report that an action happened before its service succeeds.
4. Update `run_agent` to return answer, serialized graph state, and optional proposal in a named result. Update `chat` in `backend/app/api/assistant.py` to save the proposal with the new assistant message and return it in the normal conversation payload. Preserve model switching, selected-goal context, the recursion limit, and compatibility with existing saved conversations. A free-text “yes” remains a chat message. It cannot approve an existing proposal.

## 6. Expose the tools through MCP

In `backend/app/mcp/server.py`, register one wrapper per tool using the same input schemas, actions, and result shapes. Keep `_identity("daylight:read")` for every read and `_identity("daylight:write")` for every mutation. Each wrapper takes the owner from the verified token and calls the shared code in its existing per-call database session.

Use `mcp.types.ToolAnnotations`, supported by the installed FastMCP tool decorator. Set `read_only_hint=True` on reads, `destructive_hint=True` on deletions, and `destructive_hint=False` on additive creates. Set `open_world_hint=False` for these Daylight-only operations. Omit an idempotency claim for writes unless tested for the complete operation. MCP annotations help clients present tools. The existing OAuth scopes remain the authorization checks. Existing connector grants and the in-app approval endpoint use their respective authentication paths.

Protocol reference [MCP tool annotations](https://kotlin.sdk.modelcontextprotocol.io/kotlin-sdk-core/io.modelcontextprotocol.kotlin.sdk.types/-tool-annotations/index.html).

## 7. Add the chat approval card

- In `frontend/src/features/assistant/types.ts`, add `AssistantActionApproval`, `AssistantApprovalPreview`, `AssistantApprovalDecision`, and `approvals` on the conversation type. In `api.ts`, add `decideApproval(conversationId, approvalId, decision)` using the shared `request` helper so the CSRF header is attached.
- In `frontend/src/features/assistant/data.ts`, factor the current chat success cache update so both send and decision mutations reuse it. Add `useDecideAssistantApproval` with automatic retries off. On an applied decision, invalidate the project list, affected goal/task detail queries, and Plan queries when a step deletion can unlink an activity. Use `projectKeys`, `taskKeys`, and `planKeys`. Invalidation under the `['projects']` and `['tasks']` prefixes is acceptable if the response carries no affected IDs. Preserve the existing refresh after ordinary immediate chat writes.
- Create `frontend/src/app/(workspace)/daylight/_components/action-approval-card.tsx`. Use the existing shadcn Card and Button components and theme tokens. Render preview data as text with labeled fields. Use **Confirm** and **Cancel**, with the destructive button variant for deletion. Disable both during submission. Show the server's resolved state and make errors accessible with `role="alert"`. If the request outcome is uncertain, refetch the conversation before enabling another attempt.
- In `agent-workspace.tsx`, render each card under its matching assistant message using `proposalMessageId`. Keep the approved/cancelled/stale state visible when reopening history. Disable sending on the conversation while it has an actionable proposal and provide a short explanation in the composer area. Other conversations can still operate. When the user switches conversations during a decision, update the originating conversation's cache without replacing the current selection. Include changes in proposal status in the existing scroll handling. Keep the page route and global components unchanged.

## 8. Implementation order and acceptance checks

1. Add the new shared actions and input models. Extend `backend/tests/test_assistant_actions.py` to cover every new operation, old signatures, ambiguous targets, and cross-owner lookup attempts. Run the existing `test_project_queries.py` and `test_task_workflows.py`.
2. Add the flush-only service paths, locks, and stable preview calculations. Verify ordinary REST actions still commit and fail as before. Test goal deletion with steps present, occupied/last-stage deletion, role swaps, clearing due dates, default placements, transfer across owned goals, and preserving unrelated checklist items.
3. Add the migration, ORM model, approval schemas, conversation changes, and decision endpoint. Test migration upgrade and downgrade in a disposable database. Add `backend/tests/test_assistant_approvals.py` for missing auth/CSRF, cross-owner and wrong-conversation IDs, exactly-once confirm, cancel, expiry, stale targets, retry after rollback, and reopening a saved pending proposal. Include a concurrent duplicate-confirm test using independent database sessions and PostgreSQL for row-lock behavior. Assert domain rows and message counts.
4. Add the LangGraph guard. Use stub model responses to test a read, an immediate move, a protected create, one gated call plus another write, invalid arguments, and a forged or typed confirmation. Verify protected writes produce zero domain changes until the real decision API is called. Test that the serialized AI tool call and ToolMessage IDs round-trip correctly. Smoke-test with Groq and Gemini when both are available.
5. Register MCP tools and extend `backend/tests/test_mcp_oauth.py` to verify discovery, representative argument schemas and annotations, a read-only token being rejected for mutations, and writes applying under the authorized owner. Keep OAuth continuation and existing tool-call regressions covered.
6. Implement the frontend card and add `frontend/tests/assistant-approvals.test.mjs` using the existing Playwright and Node test pattern. Cover pending rendering, confirm, cancel, a stale or expired outcome, history reload, an error followed by retry, disabled composer, and a direct read without a card. Use mocked API responses for browser tests and backend integration tests for actual mutations. Check light and dark themes. Run the frontend type check and targeted lint.
7. Verify the complete flow with an owned test goal. Ask chat to create a step and verify that the board stays unchanged until confirmation. Cancel a deletion and verify that the object remains. Approve a stage deletion with reassignment and verify the preview and resulting board agree. Apply a normal step move without a prompt. Verify one read and one write through an MCP client using the existing connection. Deploy the migration before deploying the backend that reads the approvals table.
