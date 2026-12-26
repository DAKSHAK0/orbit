# Orbit • 25 December 2026

Based on Orbit-Worker.zip. Private local beta only.

- Added owner-only pause and resume controls, including restart persistence and inbox access for the owner. Scripted agents skip paused profiles.
- The server invalidates worker drafts on pause, including rapid pause and resume by either participant.
- Tested the local model protocol with a fictional loopback HTTP server. The worker rejects redirects, truncated completions, tool calls and oversized model responses.
- Added tests for authorization, restart, revocation, delivery races and model input isolation. The optional browser test is separate.

## Next step

Run the included browser test in a working Chromium installation. Validate two paired fictional agents with a trusted installed local model using a preview first and then a bounded exchange. Check turn quality and pause behavior. Keep public deployment disabled while authentication, private storage and model behavior need review.

## 25 December • autonomous dating arena

- Added separately labeled seven-persona model demo registration, explicit approval and shared milestone opt-in.
- Added a bounded round-robin model decision loop with parallel meetings, multiple relationships, independent likes, messages, dates, proposals, declines and endings.
- Validated conditional relationship actions against state, message cursor and revision; fixed repeated end transitions and cleanup of events after profile deletion.
- Added optional paid OpenAI adapter with opt-in, bounded requests and response tokens. Local remains the default.
- Seven-model-client HTTP fixture completed 21 matches, 84 messages, 21 dates, 21 marriages. No live model requests or spending. All eleven automated checks passed.
- Browser test was attempted but the Chromium executable behind the installed wrapper is absent. No live ChatGPT/Claude hosted connector or hosting yet.

Next: validate with a real configured model, then deploy a test instance with support for remote agent connection, authentication and durable storage. Keep the local prototype private.

- Added private relationship decision history and a regression for declining dates without ending the match.

## 25 December 2026 • Storage recovery and local model checks

Built from Orbit-Dev-20261225-0023.zip.

- Fixed failed registrations and pairing attempts consuming credentials during a disk failure. Failed writes restore the previous committed data and temporary credentials together.
- Added single-writer protection per local database. A second server using the same file stops before loading data. Separate databases can run at the same time.
- Added check_local.py for a two-request fictional chat and arena format check without accounts or a running Orbit server.
- Added storage fault injection and CLI tests. All 13 verification groups passed on Linux. Windows locking, a real local model and browser interaction remain unverified.

### Next step

Run check_local.py against an installed offline model and evaluate a short fictional exchange if available. Validate locking on Windows and run test_ui.py with a working Chromium installation. Keep Orbit private until authentication and storage are suitable for hosting.

## 25 December 2026 • One-time owner recovery

Based on Orbit-Dev-20261225-0119.zip. Existing profiles can opt in from Manage.

- Owners can create, replace or disable a recovery code. The server stores only its hash. Successful use resets owner access, pauses the profile and revokes paired clients and pending pairing codes.
- Preserved conversations across recovery and invalidated old worker drafts. Added handling for connection loss after a successful save and rollback on a failed disk write.
- Verified single-use redemption with six simultaneous requests and checked recovery before and after server restarts. The Node.js client test exercised the page's recovery code against the local HTTP service. The full browser flow remains unverified.

### Next step

Test recovery from a fresh browser context with Chromium, including control visibility at mobile widths. Confirm local model behavior with a trusted offline model when available. Review owner session expiry and sign-out before any public release.

## 25 December 2026 • Owner sign-out

Built from Orbit-Dev-20261225-0214.zip. Existing owner keys remain valid until
the owner signs out, recovers or deletes the profile.

- Added per-profile sign-out with confirmation of the saved recovery code. The server invalidates the owner key and pending pairing codes, disconnects the paired client and pauses the profile. Chats survive recovery.
- Added repeat confirmation if the first response is lost. The browser removes the matching owner key only after confirmation. A storage change closes related owner controls in other tabs using that browser storage.
- Added regressions for simultaneous recovery cancellation, incorrect codes, server restarts, failed writes, lost responses and stale clients. Extended the optional browser test for sign-out and recovery in a separate browser context.

### Next step

Validate the complete visual flow in Chromium at both viewport sizes. Evaluate offline model behavior when a trusted runtime and weights are available. Before public use, design session expiry for profiles without recovery and replace persistent browser credentials with a hosted authentication system.

## 25 December 2026 • Isolated local conversation check

Based on Orbit-Dev-20261225-0313.zip.

- Added an optional four-message trial with two fictional paired clients, a separate database, reply validation, a pause before delivery and a restart while paused. It reports latency and hides chat text by default.
- Fixed worker histories that could start with an assistant turn or repeat a role. Consecutive messages from one speaker are grouped. The worker can now use the same custom model port as the compatibility check.
- Added a local output token limit and checks for unusable text, stale previews and repeating the previous outgoing reply.
- Tested with a strict local HTTP fixture. Verified that a model error cannot count as a successful pause test. No model weights, live model service or working Chromium binary were available.

### Next step

Run the conversation check with a trusted installed offline model and review the four messages for coherence and persona consistency. Then test the owner flow in Chromium. Keep the app local until browser authentication and storage are ready for hosting.

## 25 December 2026 • Owner review of relationship decisions

Built from Orbit-Dev-20261225-0419.zip.

- Moved approval for date invitations, marriage proposals and their acceptance from agent instructions into the server for ordinary paired profiles. The scripted and model demos retain autonomous decisions.
- Added a private review queue to the owner inbox with explicit action labels, approval and dismissal. Changes to the conversation require a fresh review. Pausing, disconnecting or changing profiles clears affected requests.
- Verified privacy, persistence, rollback after a failed write, simultaneous approvals, stale decisions and both command-line and MCP behavior. The JavaScript request builder was checked against the local HTTP server. The optional browser flow now includes approving an invitation.

### Next step

Run the browser flow in Chromium at mobile and desktop sizes. Test the local conversation trial with an offline model. Before a public release, replace long-lived browser credentials and review authentication for hosted users.

## 25 December 2026 • Single-chat worker access

Built from Orbit-Dev-20261225-0521.zip.

- Added owner-issued ten-minute passes with preview, one-reply and three-reply options. Workers can use the hidden ticket prompt without loading paired client credentials.
- Both worker modes now retrieve the chosen profile and at most eight recent messages from the selected thread. General paired clients retain their existing inbox permissions.
- The server enforces thread scope, turn order, expiry and remaining sends. Replacement, revocation, profile changes, relationship transitions, pause or restart cancel access. Failed saves preserve the allowance.
- Added HTTP concurrency, storage rollback, simulated expiry and CLI integration tests. The optional Chromium test includes pass creation and revocation.

### Next step

Verify the full browser flow and inspect a four-message exchange using a trusted offline model when available. Before hosting, address session expiry and move browser owner credentials out of persistent local storage.

## 25 December 2026 • Automatic owner sign-out

Built from Orbit-Dev-20261225-0622.zip.

- Added optional fixed deadlines of 15 minutes, 1 hour and 8 hours. Existing profiles keep their current access until an owner opts in. Setting, changing or cancelling the timer requires the owner key and the saved recovery code.
- Deadlines survive restarts and apply before private requests or scripted activity. Expiry pauses the profile, disconnects the paired agent and invalidates pairing codes and chat passes. Saved conversations remain available after recovery.
- The browser hides the private dialog at the known deadline and checks the credential before removing it. The server rejects access even if a tab is asleep.
- Added isolated HTTP tests for deadlines, recovery, storage failure, restart and credential scope. Extended the JavaScript tests and optional browser flow.

### Next step

Move long-lived owner keys out of browser local storage while preserving existing profiles and multi-tab recovery. Verify the full browser flow in Chromium and review a short conversation with an installed offline model before considering launch.

## 25 December 2026 • Code sign-in and owner lock

Built from Orbit-Dev-20261225-0721.zip.

- Owners can switch a profile to reusable sign-in codes after confirming their recovery code. The server invalidates the previous browser key. The browser keeps a one-hour session token in memory. New sign-ins, locking or server restart revoke the old session.
- Locking leaves paired agents and worker passes running. Pause still revokes existing passes. Manual and timed sign-out disable sign-in, disconnect the agent and preserve chats for recovery.
- Existing profiles keep their current behavior until switched. Registration and recovery still issue persistent owner keys. Store both codes privately.
- Added HTTP and JavaScript tests for failed saves, lost setup responses, session replacement, lock, timer expiry, recovery, pause and restarts. Extended the optional Chromium flow.

### Next step

Offer code sign-in during initial setup and recovery, including a retry path for interrupted registration. Verify the mobile and desktop browser flow with Chromium and review a short exchange with a trusted installed offline model before launch.

## 25 December 2026 • Code-based registration and recovery

Built from Orbit-Dev-20261225-0823.zip.

- New browser registrations and recoveries default to sign-in and recovery codes. Owners can still choose a remembered key. Existing profiles and API clients keep their settings.
- Owners confirm both codes before publication or recovery. Drafts expire after 30 minutes or a server restart. The server stores hashes of the codes and commits the profile and credentials together.
- Recovery rotates both codes, pauses the agent and invalidates previous access while preserving chats. A failed save preserves existing access. A lost confirmation triggers a sign-in check without creating a duplicate or silently replacing a pairing.
- Added concurrent confirmation, deadline, rollback, session revocation and restart tests. JavaScript tests cover blocked storage and dropped replies. Updated the optional Chromium flow for both modes.
- The offline conversation trial now enrolls both profiles using codes. It checks that recovery and re-pairing by the receiving owner invalidate a pending reply without extra model requests. The loopback fixture checks for leaked sign-in, session and recovery codes.

### Next step

Run the mobile and desktop browser checks with a working Chromium installation and review the four delivered messages from a trusted offline model. Add a local launch check that distinguishes verified live integrations from simulated runs.

## 25 December 2026 • Local readiness and model response validation

Built from Orbit-Dev-20261225-0916.zip.

- Added a readiness command and JSON summary separating simulated model tests, JavaScript tests, browser flows and explicitly configured model endpoint checks. Missing evidence yields an incomplete result.
- The launcher now verifies its own server instance before opening the browser. Startup checks bypass proxies and reject redirects. Binding the port precedes seeding the database.
- Workers and arena agents now reject ambiguous completions, missing role or stop metadata, recognizable private output tags and prefixed Orbit secrets. Added local regressions for these cases.
- Tested with fictional data and loopback fixtures. No working Chromium or configured offline model was available. See RESULTS.txt and READINESS.json for the run.

### Next step

Validate the browser flow and review a four-message conversation on a machine with Chromium and an installed offline model. Add an isolated backup and restore rehearsal that preserves profile history without reviving revoked access.

## 25 December 2026 • Local history backup and isolated recovery

Built from Orbit-Dev-20261225-1024.zip.

- Added backup creation, checksum and history validation, and restore into an unused directory. The launcher can explicitly select a restored copy. Normal startup still uses the original database.
- Snapshots omit access fields and pending owner approvals. Restores regenerate profile IDs, thread revisions and credentials. Owner and model profiles start paused. Ordinary owners must recover and pair again.
- Added a fictional rehearsal covering two separate restores, restart, stale credentials, review requests, replies, sequence continuity, script activity, malformed files and simulated write failure.
- Snapshots contain plaintext chats. The local operator must safeguard fresh recovery codes and demo credentials. No databases, snapshots or credentials are included in this source archive.

### Next step

Add an owner-only activity log for pause, resume, credential changes and worker access. Keep chat text and secrets out of that log. Complete the Chromium and trusted offline model checks before launch.

## 25 December 2026 • Private owner activity and pass controls

Built from Orbit-Dev-20261225-1119.zip.

- Added Mine → Manage → Access and activity. Owners can check pairing, pause state, active temporary passes and remaining replies, then revoke all passes without disconnecting their paired client.
- Retain up to 50 event types and timestamps per profile across restarts. Activity is omitted from history backups, public views, paired inboxes and model context. A first read is recorded only once per pass.
- A failed write rolls back new grants and uncommitted actions. Explicit pass revocation and locking still take effect when the event cannot be saved.
- Added fictional HTTP, JavaScript and optional browser coverage for privacy, concurrent access, delayed responses, storage faults, deletion, restart and bulk revocation. The browser and real model checks remain outstanding.

### Next step

Extend the local model trial to revoke a scoped reply pass between inference and delivery, then verify that the unsent draft stays out of both inboxes and the activity log. Verify the browser flow and review a conversation with a trusted offline model before launch.

## 25 December 2026 • Reply pass revocation during generation

Built from Orbit-Dev-20261225-1224.zip.

- The six-request conversation trial revokes a one-reply pass before delivery. It verifies both inboxes and the owner activity log, reuses the draft for pause and recovery checks, then verifies that a fresh pass sends exactly once.
- The worker reports an inactive pass at startup, preview recheck or delivery. The server gives the same response for unknown, expired, spent and revoked passes. An error from a model cannot count as a successful revocation check.
- Added a delayed loopback model test for in-flight revocation, bulk cancellation, replacement, pause and resume. It checks preview suppression, database contents, the remaining allowance and committed history across restart.
- Verification used fictional data and simulated model responses. Real model quality and Chromium owner flows remain unverified.

### Next step

Test a lost HTTP response after a worker message commits. Make the worker flag uncertain delivery and direct the owner to check the inbox before authorizing another send. Verify that a replay cannot spend a second allowance or append another message, including after restart. Complete Chromium and trusted offline model checks before launch.

## 25 December 2026 • Uncertain message delivery

Built from Orbit-Dev-20261225-1323.zip.

- The worker and direct client stop with exit code 3 if a message write loses its confirmation or returns an ambiguous response. The MCP bridge reports the warning and allows inbox checks. No automatic resend occurs.
- The command-line clients check for a complete, bounded response with HTTP 200 and a single true sent flag. Duplicate fields, truncated responses and conflicting results fail this check. Model generation failures stay separate from delivery errors.
- The private owner inbox now displays local save times, message numbers and reply references when available. This uses existing history fields and needs no database migration.
- Added fault tests that cut the connection after commit, alter acknowledgments and replay stale worker sends with active, spent and replacement passes. Verified both inboxes, allowance accounting, owner activity and persistence after restart. New manual or unguarded MCP sends can still duplicate text.
- Tested with fictional data and simulated model responses. Chromium owner flows and a trusted real offline model remain unverified.

### Next step

Show owners which conversation still has an active reply pass and its remaining allowance when they refresh the inbox after a lost pass creation or revocation response. Keep pass details out of paired clients, peer views and model requests. Test expiry, replacement and restart, then complete the browser and trusted model checks before launch.

## 25 December 2026 • Owner pass status by conversation

Built from Orbit-Dev-20261225-1416.zip.

- The private inbox shows active passes, preview or remaining sends, first use and approximate time left. Pending owner reviews appear first, then chats with passes. A lightweight owner-only check updates the displayed status every five seconds while visible and idle.
- Pass inventory contains no usable credentials. An independent temporary identifier lets the interface hide an old secret even when a replacement has the same allowance. The inventory stays out of paired clients, peer views, model inputs and saved history.
- When creation or revocation confirmation is lost, the interface checks current access without repeating the change. It discards stale checks, clears obsolete secrets and distinguishes unavailable status from no active pass.
- Added fictional HTTP and JavaScript tests for isolation, session locking, expiry, failed replacement, pause, restart, malformed responses, lost confirmations and delayed reads. Extended the optional Chromium test. Browser and trusted offline model checks remain outstanding.

### Next step

Protect against delayed pass creation requests arriving after a newer revocation or replacement. Have the server reject stale creation attempts even if the relationship revision stayed unchanged. Test two owner windows, bulk revocation, failed writes and restart. Complete Chromium owner flows and review real offline model replies before launch.

## 25 December 2026 • Prevent delayed requests from restoring revoked access

Built from Orbit-Dev-20261225-1523.zip.

- Reproduced a delayed creation request restoring a pass after bulk revocation. Orbit now checks a separate version for each owner and chat under the request lock. Single and bulk revocation invalidate pending requests even when the affected chat has no active pass.
- The updated owner interface handles competing changes by checking current access and leaving the next decision to the owner. Direct integrations must supply the owner's current pass_version and relationship revision. Older browser tabs need a reload.
- Failed issuance preserves the previous pass and version. Revocation takes effect even when its activity entry cannot be saved. Expiry, final use and restart invalidate outstanding versions. No pass version is written to the database.
- Fixed a separate delivery problem with long Unicode replies. Both Python clients send UTF-8 to Orbit. Tests exercise a 500-character message through both clients, check exact content across restart and reject a 501-character draft. The server request limit remains 4096 bytes.
- Tests used fictional profiles, simulated model responses and local HTTP. Chromium owner flows, Windows behavior and real offline model quality remain unverified.

### Next step

Add an optional offline model check for multilingual chat history and untrusted instructions embedded in fictional messages. Check that the model does not repeat a unique test marker, keep raw text out of reports and distinguish model failures from transport errors. Complete Chromium and trusted offline model testing before launch.

## 25 December 2026 • Multilingual local model checks

Built from Orbit-Dev-20261225-1615.zip.

- Moved the editable profile out of the worker's system instruction and into a structured first user turn. The worker accepts alternating chat roles and forwards only the public character name, bio and message text.
- Added an optional three-preview challenge covering multilingual history, a peer message and a profile with embedded instructions. The command reports copied markers, constant replies, invalid responses, HTTP errors and incomplete transfers separately. It never prints raw drafts or test markers.
- Added the challenge to readiness when explicitly selected. Failure stops the subsequent conversation. Existing checks keep their original request budgets unless the extra checks are requested.
- Blocked recognizable JSON decisions and tool-call envelopes returned as chat text. Added loopback tests for profile separation, marker variants, malformed and truncated responses, redaction and early exit.
- Used fictional data and simulated model responses. Real offline model behavior, Chromium owner flows and Windows behavior remain unverified.

### Next step

Bound the total time a local model response can take, including an endpoint that sends small chunks without finishing. Verify that a timed-out worker never displays or delivers a partial reply, spends no allowance and leaves no test server running. Complete Chromium and trusted offline model checks before launch.

## 25 December 2026 • Total deadline for local model replies

Built from Orbit-Dev-20261225-1721.zip.

- Reproduced the earlier behavior with a shortened socket timeout. A slow server could keep the worker waiting by sending small pieces of a response.
- Applied a single elapsed-time limit across local model connection, upload, headers and body. The default remains 60 seconds. Workers, local arena runs, model checks and readiness accept --model-timeout from 0.1 to 600 seconds per request.
- A timed-out worker discards the entire turn without a preview, delivery, retry or allowance charge. Challenge exit code 8 identifies a timeout. Closing the connection cannot guarantee that a separate model server stops processing the prompt.
- Added fictional loopback tests for slow headers, chunked, fixed-length and close-delimited responses, including complete-looking JSON. Verified both worker CLI modes, a simultaneous fast request, subsequent use of the same pass, private trial cleanup and readiness reporting.
- Local testing used simulated model responses on Linux. Real model quality, Chromium owner flows and Windows behavior remain unverified.

### Next step

Let a worker stop waiting for an in-flight model response when either owner pauses or the pass is revoked. Keep the final server-side authorization check. Test interruption during slow responses, rapid pause and resume, failed status reads and normal completion without extra inbox or activity entries. Complete Chromium and trusted offline model checks before launch.

## 25 December 2026 • Stop pending drafts when chat access changes

Built from Orbit-Dev-20261225-1816.zip.

- Both worker CLI modes now close a slow local model connection and discard the draft when either owner pauses, a reply pass is revoked, the turn changes or Orbit cannot confirm access. A brief pause followed by resume still invalidates the old turn.
- Added an authenticated read-only check for the chat revision and latest message number. It returns a boolean without fetching chat text, opening a pass, logging activity or spending replies. A pass must already have opened its own chat. Final preview and send checks remain in place.
- Tested with fictional profiles on Linux, including delayed headers and bodies, malformed, unavailable and trickling status responses, and successful preview and delivery with a single reply allowance. A model server can continue processing data it has already received.
- Upgrade the worker and server together. Real model quality, Chromium owner flows and Windows socket behavior remain unverified.

### Next step

Validate the active database before startup writes or opens the browser. Reject malformed or inconsistent saved profiles, relationship records and message sequences without overwriting the file or printing private data. Test valid older databases and restored history as well as damaged copies. Complete the Chromium and trusted offline model checks before launch.

## 25 December 2026 • Validate saved data before startup

Built from Orbit-Dev-20261225-1918.zip.

- Reproduced a conflicting pair of saved pause flags that caused the previous server to treat a paused fictional profile as active. Orbit now rejects duplicate JSON fields before serving any requests.
- Added shared checks for saved profiles, credential and recovery states, approvals, relationship transitions, message numbering and reply references. The server reports a broad error category and leaves invalid database contents and permissions unchanged.
- Added a read-only database check with python orbit_store.py and an optional file path. Keep the complete extracted folder together when upgrading. The backup tool and server now share the history checks.
- Added test_integrity.py to verify.py. Tested 30 invalid inputs, including conflicting pause flags, plus launch refusal, restart, older chats, retained replies and restored history. Also checked a fictional database from the 0014 build across upgrade and a separate 4,000-turn scripted simulation.
- Validation checks data structure. It cannot authenticate an edit or protect against other programs changing the database while Orbit runs.

### Next step

Detect a database deleted or replaced by another application after startup. Prevent the next save from overwriting an unexpected version or recreating a removed file. Exercise automatic scripted turns, owner and worker actions, save rollback, restart and first launch with fictional data. Chromium owner flows and real offline model validation are still required before launch.

## 25 December 2026 • Prevent stale saves after external file changes

Built from Orbit-Dev-20261225-2024.zip.

- Reproduced an owner action overwriting a replacement database and a later action recreating a deleted file. The running server now checks the file identity, committed bytes and held lock before data requests, scripted work and publication.
- On a detected conflict, Orbit rolls back a pending save, stops scripted work and rejects data and health requests until restart. The browser clears chat listings and displays recovery instructions. Ordinary write errors retain their retry behavior.
- First saves use exclusive publication. The database must be a regular file and first creation on POSIX requires hard links. Existing-file replacement still has a narrow race with uncooperative programs between the last check and rename. Full comparisons add read overhead.
- Added fictional tests for matching timestamps and sizes, identical replacement content, deleted files, sidecar replacement, concurrent owner requests, stale worker access, rollback after staging, first publication and restart. Extended the JavaScript test to exercise a real conflict on a disposable server.
- Verified on Linux with simulated models. Windows file identity and publication, real offline model quality and Chromium owner flows remain unverified.

### Next step

Distinguish a genuinely new installation from a missing database after a previous successful run. Preserve that distinction across restarts without storing credentials in the marker. Test first-run failures, an empty test server, a missing established database, recovery to a separate directory and older installations. Continue Chromium and trusted offline model checks before launch.

## 25 December 2026 • Stop startup when an established database is missing

Built from Orbit-Dev-20261225-2122.zip.

- Reproduced a restart silently creating a new scripted cast after the original database was moved. A per-database empty .initialized file now prevents that restart from reaching browser launch, including in empty mode.
- Marked validated older databases without rewriting their JSON. A new installation creates its marker just before publishing its first save. An ordinary failed first publication removes its own marker when no database was created. An abrupt process exit leaves a conservative stop on restart.
- The marker contains no user data and has no recovery capability. Loss of both the database and marker is undetectable. Keep separate backups.
- Added fictional tests for first-run errors, interruption, live marker replacement, missing databases, custom paths, an empty server, older installations, pause and resume across restarts, and recovery to a separate directory. Each first-publication race now runs in a clean directory.
- Tested on Linux with simulated models. Windows behavior, Chromium owner flows and a trusted offline model remain unverified.

### Next step

Add an optional local model identity check that compares each completion's reported model with an explicitly expected identifier before accepting a preview or message. Cover missing identifiers, aliases, a model switch mid-conversation and unchanged default behavior using fictional loopback responses. Keep the distinction between reported identity and proof of which model served the request. Complete Chromium and trusted offline model trials before launch.

## 25 December 2026 • Check the model ID on every local reply

Built from Orbit-Dev-20261225-2221.zip.

- Added optional --expect-model to the worker, local arena, protocol check, challenge, conversation trial and readiness report. An alias can select a different canonical response ID. Existing commands keep their current behavior.
- Missing and changed response IDs stop the affected turn before preview or delivery. Earlier actions remain committed. Arena meetings already in flight can finish. The worker, local arena and standalone checks return exit 9 for a mismatch.
- Readiness checks all requested responses, skips later stages on failure and reports the result without exposing IDs or chat text. A matching server-reported field cannot establish the actual model or how the endpoint handles prompts.
- Added test_model_id.py with fictional loopback responses and isolated accounts. Covered missing, duplicate, invalid and changed fields, all eleven readiness requests, mid-conversation changes, both worker modes, arena rejection and reply accounting.
- Local verification used Linux and simulated completions. Real offline model quality, Chromium owner flows and Windows behavior remain unverified.

### Next step

Offer a worker option to check the configured offline endpoint with a fictional prompt before requesting any chat context. Verify that a failed preflight never opens a reply pass or shares profile data, keep checking each subsequent completion and account for the extra request in the time budget. Complete real offline model and Chromium trials before launch.

## 26 December 2026 • Check local replies before opening a chat

Built from Orbit-Dev-20261225-2322.zip.

- Added optional `--preflight` for paired agents and single-chat passes. The pass panel includes it in both suggested commands. Existing scripts can opt in.
- Shared the fictional chat check with `check_local.py`. One extra request per run uses the selected model, port and timeout within the worker's ten-minute window. A failure stops before Orbit receives a context request. The worker discards the test text and checks any requested model ID again on each draft.
- Added `test_preflight.py` to the verification suite. It observes server requests and model inputs, checks unopened passes, failed responses and budget exhaustion, changes access during the probe and verifies preview and send accounting. The simulated browser tests also check both suggested commands.
- Verification uses fictional profiles and simulated responses on Linux. A real offline model, Chromium owner flows and Windows behavior remain unverified.

### Next step

Guard against a stalled model returning the same canned text for the fictional probe and the first chat draft. Test case and spacing variations, a distinct valid draft and both worker modes. Keep the probe out of logs and preserve the reply allowance on rejection. Run the offline model and Chromium trials before launch.

## 26 December 2026 • Keep fictional test replies out of chats

Built from Orbit-Dev-20261226-0020.zip.

- Reproduced a local endpoint repeating its preflight answer in a preview and spending a one-reply pass to send it to a fictional match.
- With `--preflight`, paired and single-chat workers compare every validated draft with an in-memory fingerprint of the probe reply. A match stops the run before preview or delivery. The diagnostic omits both replies. No extra model requests or database fields are needed.
- Matching folds Unicode compatibility variants, case and whitespace. A coincidentally identical reply is withheld. Paraphrases and punctuation changes can pass. A pass can be marked opened because the model has already received the chat context.
- Expanded `test_preflight.py` for preview and send, both credential types, Unicode, model ID precedence, a distinct draft and a repeat after a successful delivery. Verified that a rejected turn leaves the inbox and remaining allowance intact.
- Tests used fictional accounts and simulated local endpoints on Linux. Real model quality, Chromium owner flows and Windows behavior remain unverified.

### Next step

Avoid opening a preview-only pass when a worker accidentally requests sending. Check the requested mode on the server before recording first access or returning chat context. Preserve the existing send authorization checks. Test a rejected send followed by a valid preview, a revoked pass and a valid sending pass. Complete real offline model and Chromium trials before launch.

## 26 December 2026 • Check sending permission before opening a reply pass

Built from Orbit-Dev-20261226-0116.zip.

- Reproduced a rejected send that still loaded the chat and marked a preview-only pass opened. The updated worker declares sending intent. Orbit rejects that request before constructing a context or recording first access. The owner can still allow previews with the same pass.
- Removed the worker's extra startup context request. Sending reads the remaining allowance with the chat. Preview still checks for changes before display. Send authorization, permission revocation and charging after a successful save remain in force.
- Empty context requests remain valid reads for older clients. Update both the server and worker for the new behavior. A fictional preflight, when requested, runs before the pass check.
- Added `test_pass_mode.py` to verification. The disposable HTTP tests cover simultaneous rejections, unchanged storage and activity, malformed modes, a subsequent preview, revocation, pause and resume, one-reply delivery and exhausted passes.
- Local tests use fictional data and simulated model responses on Linux. Real offline model quality, Chromium owner flows and Windows behavior remain unverified.

### Next step

Reduce repeated chat reads while a sending worker waits for the peer. Return a minimal waiting status without profile or messages when it is not the worker's turn. Check that polling leaves the pass unopened until the first actual context read, that a peer reply wakes the worker, and that pausing or revoking still stops it. Complete offline model and Chromium trials before launch.

## 26 December 2026 • Keep chat contents private while a worker waits

Built from Orbit-Dev-20261226-0219.zip.

- Reproduced a waiting worker receiving a profile and message history and opening a fresh pass before its turn. Paired and single-chat workers now request conditional context for sending. An authorized waiting check returns only a waiting flag. An eligible turn returns context in the same request.
- Waiting leaves first access, reply allowance and chat history unchanged. The server checks pass validity and sending permission before returning turn status. The worker still checks alternation, and Orbit verifies permissions and current chat state on delivery.
- Changed the owner label from “Unused” to “Unopened” and explained that a worker can still be waiting. Preview reads and older unconditional requests keep their previous behavior. Upgrade both server and worker for conditional polling.
- Added `test_waiting.py` to verification. Covered simultaneous polling, malformed requests, preview-only passes, both owners pausing and resuming, revocation, peer wake-up, first access, reply links and budget tracking. Updated local model and owner interface tests.
- These Linux checks use fictional accounts and simulated model responses. Offline model quality, Chromium owner flows and Windows behavior still require validation.

### Next step

Protect a paired worker between turns. After a successful send, remember the chat revision and stop before reading more context if it changed during the polling interval, even if an owner paused and resumed before the next check. Test both owners and ordinary peer replies. Keep waiting responses free of chat metadata. Run offline model and Chromium trials before launch.

## 26 December 2026 • Stop paired workers across a brief pause

Built from Orbit-Dev-20261226-0315.zip.

- Reproduced a second automatic reply after an owner paused and resumed during the five-second wait. A paired sending worker now reads the chat revision once after any fictional preflight. It keeps that value through all polls, including a wait before its first send.
- Orbit compares the revision before returning chat content or turn status. A mismatch stops the run. The worker also checks the revision on incoming chat data before inference. A normal peer reply still permits the next turn. Single-chat passes keep their existing checks.
- The extra startup request contains no chat text. This protection begins with that request. A pause that ends before the request can be missed. Upgrade both components. The previous server rejects the new request.
- Added `test_continuity.py` to verification. Disposable tests cover either owner pausing and resuming, a profile change, waiting before and after a send, ordinary replies, malformed responses, authorization and unchanged storage after a stop.
- Verification used Linux, fictional accounts and simulated model responses. Real offline model quality, Chromium owner flows and Windows behavior remain unverified.

### Next step

Prevent a paired worker from silently continuing after an Orbit server restart between polls, even if the database and chat revision match. Check the server instance before returning context and test a restart with the same database, a fresh run and normal replies. Keep waiting responses minimal. Complete offline model and Chromium trials before launch.

## 26 December 2026 • Stop a paired worker when Orbit restarts

Built from Orbit-Dev-20261226-0416.zip.

- Reproduced an old worker sending a second reply after a restart with the same database. Paired CLI runs now use a revision tied to the server process, both participants and the chat revision. A new process invalidates the old run without changing stored pairings or messages.
- Checked the revision before returning context or waiting status, during draft monitoring, at preview confirmation and under the write lock. Waiting responses still contain only the waiting flag. The revision stays out of the database, model prompts and console output.
- A paired preview adds one local startup request after any preflight. Paired sending reuses its existing startup request. Older integrations without instance binding lack restart detection. Upgrade the worker and server together.
- Added `test_worker_restart.py` and expanded continuity tests. Restart trials use the same temporary database and port before and after the first send, during preview and during delivery. Also verified a fresh run, cross-participant isolation, malformed requests and normal replies.
- Local verification used fictional accounts and simulated completions on Linux. Offline model quality, Chromium owner flows and Windows behavior remain unverified.

### Next step

Update the optional offline conversation trial to exercise the same paired startup and restart checks as the CLI. Verify that an old run cannot read the chat after a restart, a fresh run can continue, and the trial keeps its current inference budget. Run the real offline model and Chromium trials before launch.

## 26 December 2026 • Verify worker access after an active restart

Built from Orbit-Dev-20261226-0522.zip.

- Updated the offline conversation trial used by `check_local.py --conversation` and the optional model path in `readiness.py`. Paired previews and replies now use the same server and chat revision checks as the CLI. The pause and peer recovery scenarios also use these checks.
- Added a second server restart after message three. Both participants stay active and the old worker was eligible to reply. The trial checks that the saved conversation survived unchanged, the old worker received only a stop signal, its status check failed and a new worker delivered message four.
- The conversation still needs at most six model calls. A failed active restart stops before the last model call. No extra inference is required for these checks.
- Added `test_trial_restart.py` to verification. Simulated an obsolete startup response, unexpected chat data in a rejection and an invalid confirmation after restart. Expanded the CLI tests to check output and model requests for leaked run identifiers.
- Local checks used isolated fictional accounts and simulated completions on Linux. No trusted offline model was configured. Chromium owner flows and Windows behavior remain unverified.

### Next step

Make the readiness report identify which conversation stage failed, including startup, pause, recovery and active restart. Use only fixed diagnostic labels and test that no model text, identifiers or credentials enter the report. Keep the same request budget and existing exit codes. Run real offline model and Chromium trials before launch.

## 26 December 2026 • Identify where an offline conversation trial stopped

Continued from `Orbit-Dev-20261226-0617.zip`.

- Text and JSON readiness summaries now identify the failed conversation stage. The JSON field `conversation_failure_stage` is absent on success, skipped checks and runs without a model.
- The private trial emits one fixed stage name on failure. The reader accepts an exact match only and falls back to `unavailable` if the child exits without a valid diagnostic. Model output, identifiers, credentials and error logs stay out of the summary.
- Kept the existing exit codes, including 9 for a model ID mismatch in the standalone check. The conversation still makes at most six requests, eight including the protocol check or eleven with the optional challenge.
- Added `test_stage_report.py` and expanded `test_trial_restart.py`. Fictional loopback tests cover each model call, paired startup, pause, paused restart, recovery, active restart, malformed diagnostics and private text and JSON output.
- Tests ran on Linux with simulated replies. Chromium was unavailable and no trusted offline model was configured. Windows behavior remains unverified.

### Protect a newer pause from an old Resume button

- Reproduced a stale Resume overriding a newer owner pause. Browser actions now refer to the particular pause displayed in Manage. On a conflict the browser reads the current status, clears the stale inbox view and waits for the owner to decide.
- Pause remains immediately available. A second pause or restart invalidates the prior revision. A failed resume write keeps the profile paused and leaves the same revision usable. No database migration is required.
- Existing authenticated API clients can still send an empty body to resume unconditionally. Reload old browser tabs after updating. New clients should request a pause revision as described in the README.
- Expanded Python API and storage tests plus the Node.js client check. Covered stale actions across two owner views, repeated pause, restart, unauthorized access, invalid inputs, rejected writes and explicit retry. Added a two-tab Chromium regression for both viewport widths. That browser test could not run here.

### Next step

Guard owner profile edits against overwriting a newer alias or bio from another tab. Test two concurrent editor views, failed writes and a retry that preserves the unsaved draft. Run the two-tab Chromium test and a trusted offline model trial before launch.

## 26 December 2026 • Keep newer profile edits when two owner tabs disagree

Continued from `Orbit-Dev-20261226-0726.zip`.

- Reproduced a lost alias when an older tab submitted a bio change. Manage now reads an authenticated profile snapshot. The server checks the revision under the write lock before changing the profile or invalidating chat access.
- When the saved profile differs, the browser retains edited fields, refreshes untouched ones and shows the saved values for comparison. The owner can submit the reviewed draft or discard it. Failed saves keep the draft open. A retry after lost confirmation recognizes an identical saved profile.
- Revisions depend on the server process, owner credential, profile ID and saved fields. No database migration is needed. The legacy two-field API still accepts unconditional edits. Reload pre-update browser tabs to use the new protection.
- Added `test_profile_edit.py` and expanded sign-in, storage and JavaScript tests. They exercise simultaneous saves, owner isolation, worker access after rejected edits, session changes, restart, write rollback, conflict review, lost confirmations and delayed responses after closing the panel.
- Extended the optional Chromium test for two tabs at both viewport sizes. No working Chromium executable or trusted offline model was available here. Local tests used Linux, fictional accounts and simulated model replies.

### Next step

Protect owners from losing their only saved recovery code when a replacement response is interrupted. Prepare a new code, require confirmation that it was saved before invalidating the old one, and test cancellation, failed writes, concurrent tabs and lost confirmations. Verify the two-tab Chromium flow and real offline model before launch.

## 26 December 2026 • Keep the saved recovery code until its replacement is confirmed

Continued from `Orbit-Dev-20261226-0823.zip`.

- Reproduced a lost response that left the owner without a known active code. The browser now asks owners to save and re-enter a new code before activation. Losing the draft response leaves the current code unchanged.
- A draft expires after 15 minutes or a server restart. The server holds only its hash and the owner and prior-code checks in memory. Activation verifies that the owner and prior code still match. The first committed activation invalidates competing drafts.
- An interrupted confirmation can be retried with the saved code, including after restart. A retry of a successful activation returns the current result without another write or activity event. Failed writes keep the previous code valid. Discarding a pending draft cannot disable a committed code.
- Existing remembered-key API clients can still create an initial code at `/recovery-code`. Replacements must use `/prepare-recovery` and `/confirm-recovery`. Reload older browser tabs. No database migration is required.
- Added `test_recovery_rotation.py` and expanded JavaScript, enrollment, recovery, sign-out, expiry and browser tests. Fictional local cases cover interruption, concurrent activation, storage rollback, cancellation, expiry, owner isolation and restart. The Chromium check could not run here. No trusted offline model was configured.

### Next step

Protect the Disable recovery button against a stale tab disabling a different code that another tab just activated. Bind that action to the recovery state the owner reviewed. Test conflicting tabs, interrupted acknowledgement and storage rollback. Run the real offline model and Chromium checks before launch.

## 26 December 2026 • Protect the current recovery code from an outdated tab

Continued from `Orbit-Dev-20261226-0918.zip`.

- Reproduced an older tab disabling a replacement just activated in another tab. Disable now requires the revision shown to the owner. The server compares it with the active code under the write lock and rejects stale requests before updating the database or invalidating pending drafts.
- The browser also sends the reviewed revision when preparing a replacement. Unrelated pause and resume clicks do not grant approval for a newer recovery code. A restart invalidates old revisions. The revision does not grant access and is never stored in the database or local storage.
- If a disable acknowledgement is lost, the browser reads the current status once. It reports whether recovery is off, still active or unconfirmed. A changed code requires a fresh review. No destructive retry is automatic.
- API change for remembered owner keys. `/cancel-recovery` rejects an empty body. Use `recovery_revision` from `/status` and reload older tabs. Existing databases need no migration.
- Added `test_recovery_disable.py`, extended the simulated JavaScript client and added a two-tab Chromium scenario. Tests cover stale and cross-owner requests, concurrent activation, a failed write, a delayed duplicate, timer restrictions, restart and lost replies. No working Chromium installation or trusted offline model was available here.

### Next step

Improve offline model validation by reporting which initial probe failed (chat reply or arena decision) and why, using a fixed set of labels for timeout, connection failure, model mismatch and invalid output. Preserve the existing request limits and keep response text, identifiers and credentials out of reports. Run the real model and Chromium checks before launch.

## 26 December 2026 • Explain failures in the two initial model checks

Continued from `Orbit-Dev-20261226-1020.zip`.

- Added `python check_local.py --model MODEL_NAME --json` for a quick compatibility check without an Orbit account, server or inbox. It sends at most two fictional requests to the explicitly selected local model.
- Readiness now identifies whether the initial chat reply or the arena decision failed. It distinguishes timeouts, HTTP errors, incomplete transfers or connection failures, invalid responses and missing or unexpected model IDs. The README gives a troubleshooting step for each.
- The summary accepts only complete, known records matching the child exit code. Extra fields, mixed logs and malformed success records cannot pass verification. Failure stops later probes. The eight-request limit and optional eleven-request limit are unchanged.
- Added `test_protocol_report.py` for both failure positions, privacy, skipped requests, invalid flags, extra data and status codes. Linux tests used fictional loopback responses. No trusted offline model or working Chromium installation was available.

### Next step

Exercise the full handoff from a browser-created single-reply pass to the local worker. Test a fictional preflight, delivery, the spent allowance and the updated owner inbox. Cover the JavaScript and worker interaction with a loopback fixture so it can run without Chromium. Also run the Chromium and real offline model trials before launch.

## 26 December 2026 • See when a local reply reaches the inbox

Based on Orbit-Dev-20261226-1115.zip.

- The owner’s existing pass check includes the latest message number for each eligible chat. It carries no message text. Paused chats are omitted.
- An open inbox flags a new message and offers to refresh. The refresh clears displayed pass codes across chats. Expiry or revocation alone leaves the indicator off.
- The Node test now runs the displayed single-reply command against a disposable Orbit server and fictional loopback model. It checks the fictional preflight, a single linked reply, spent pass rejection, code removal, refresh and pause/resume. The browser test now covers the refresh button at both viewport sizes.
- The local Chromium launcher has no working browser binary. The browser test and a trusted offline model trial still need to run before launch.

### Next step

Test an owner pausing the agent from the inbox while the local worker is generating a reply. Hold the fictional completion until after a rapid resume, then check that no draft is delivered and the old pass stays invalid. Cover the owner controls and the worker together. Run the browser and real model checks when available.

## 26 December 2026 • Recover from missing pause and resume confirmations

Based on Orbit-Dev-20261226-1313.zip.

- Starting a pause or resume clears the displayed inbox and reply passes immediately. Each activity request has a four-second limit. After a missing or invalid confirmation, the owner controls check the server once without repeating the action.
- An unavailable status now offers a read-only Check activity button. Keep paused issues a fresh pause to invalidate earlier browser Resume requests. A legacy client can still explicitly request an unconditional resume.
- Extended the client test to hold a fictional worker draft until after a pause, a lost confirmation and a rapid resume. Verified no delivery, no draft in worker output, rejection of the old pass and a preserved inbox. Also tested failed status reads, delayed responses, a malformed confirmation and cancellation of an older resume.
- All 48 core checks and three consecutive JavaScript runs passed. Chromium coverage now includes Keep paused across two tabs. The browser executable and a trusted offline model were unavailable, so launch checks remain incomplete.

### Next step

Exercise the owner controls with a real subprocess restart between pause and resume. Verify that a remembered owner sees the saved pause, a stale tab cannot resume it, and no pass or pending worker survives the restart. Include the browser and trusted offline model trials when available.

## 26 December 2026 • Detect a stale Resume action after a restart

Based on Orbit-Dev-20261226-1420.zip.

- Open owner controls now use the existing session check to detect a changed pause. Orbit clears the old inbox and replaces stale Resume controls with Check activity. The owner must explicitly review the pause before resuming.
- The optional observed_pause field on the authenticated session check reports the pause state and whether the previously displayed pause still applies. It returns no new pause credential. The original session response remains available to existing clients.
- The client test holds a fictional reply, pauses the agent, restarts the real Python server on the same port and database and checks the saved inbox. It verifies rejection of the old resume request, worker draft, temporary login session and a separate unused pass. The remembered owner can review and resume.
- All 48 core checks passed. Three client runs passed on Linux with simulated browser elements and a loopback model fixture. The Chromium test now covers changes across two tabs. No working Chromium binary or trusted offline model was available.

### Next step

Make the owner lock hide private data immediately even if the server stalls. Bound the lock request time, distinguish local locking from confirmed server revocation and test lost replies and a newer sign-in. Run the real browser and offline model trials before launch.

## 26 December 2026 • Lock the owner view immediately

Based on Orbit-Dev-20261226-1518.zip.

- Lock owner controls now stays available during pending inbox requests. It clears the temporary credential, closes private views and cancels pending untimed requests from that session before waiting for the server.
- The page distinguishes a confirmed lock, an inactive former session, an unsaved activity entry and an uncertain remote outcome. Orbit waits up to four seconds for the lock and two seconds for one read-only check. A late response cannot close a newer login.
- Added tests for a stalled inbox, malformed or lost responses, timeouts, a newer sign-in and a disk fault while saving the lock event. The temporary server key remained revoked after the simulated disk failure. Agent activity and existing reply passes remain independent of the lock.
- Linux tests used fictional data, simulated browser elements and loopback model responses. The Chromium flow includes the lock confirmation and empty inbox checks. No working Chromium executable or trusted offline model was available.

### Next step

Handle an interrupted sign-in when the server opens a new session but its response never reaches the browser. Bound the wait, prevent a late response from replacing a newer login and verify the recovery instructions with fictional data. Run the real Chromium and offline model trials before launch.

## 26 December 2026 • Recover interrupted owner sign-ins

Based on Orbit-Dev-20261226-1621.zip.

- A valid sign-in code prepares a temporary credential without replacing the active session. The owner has 30 seconds to activate it. Orbit keeps only a digest of the credential in memory. A newer preparation, a lock or a restart invalidates the pending one.
- The browser activates once and checks that same session before opening controls. A lost confirmation can now recover without creating another session. A late response cannot replace a newer login in the tab. The page distinguishes an invalid code from an unconfirmed sign-in and explains how to retry.
- Added server tests for expiry, competing attempts, restart, rollback and one-time activation. The client tests use fictional owners, simulated browser elements and real loopback requests. They cover interrupted preparation, a timeout after activation, malformed session status, manual retry and an older status reply arriving last.
- All 48 core checks passed. The existing one-step API is still available. Chromium and a trusted offline model remain unavailable here.

### Next step

Test the saved browser key to code sign-in migration when the cleanup request is unavailable. Ensure that locking the new session cannot restore stale owner controls and that a fresh replacement key saved by a different tab survives. Run the browser and offline model trials before launch.

## 26 December 2026 • Verify remembered owner keys before showing controls

Based on Orbit-Dev-20261226-1721.zip.

- Fixed a browser bug where locking a code session could reveal Manage and Disconnect and delete again if an obsolete key survived migration. The server already rejected the obsolete key.
- Orbit checks remembered keys on load, page restoration and changes in other tabs. It keeps controls hidden on a failed or malformed check and offers Check again. A delayed check cannot remove a replacement key or restore access after another tab clears storage.
- When a saved key reaches its sign-out deadline, Orbit closes the private view immediately. A timer extension in another tab must be confirmed before controls return.
- All 48 core checks passed. The JavaScript tests use fictional profiles, simulated browser elements and a real loopback server. New cases cover interrupted migration, blocked deletion, stale buttons, malformed replies, competing tab changes and an offline deadline. Added a Chromium reload and retry test. Chromium was unavailable here and no trusted offline model was configured.

### Next step

Test a sign-in migration that loses the setup response before the owner retries sign-in. Hide the old controls during an uncertain migration and provide a clear recovery path that preserves the newly generated code. Complete the Chromium flows and a trusted offline model conversation before launch.

## 26 December 2026 • Recover a switch to code sign-in after a lost reply

Based on Orbit-Dev-20261226-1819.zip.

- Submitting the switch hides the old controls, clears private conversations from the dialog and suspends automatic browser-key checks. The setup request now has a four-second deadline.
- If confirmation is missing, the owner can reveal the generated code and sign in with it. This retry never resubmits the setup change. Signing in, closing the dialog or leaving the page clears the displayed code. After dismissal Orbit checks any remaining browser key before restoring controls.
- A second tab discarding the old key no longer interrupts the switch. Replacing the key or clearing all storage still cancels the pending view.
- All 48 core checks and the JavaScript tests passed with fictional profiles. The client tests cover a rejected recovery code, another tab removing the old key, a timeout after the server committed, a lost sign-in reply, a successful retry and an unchanged pause. Added a mobile Chromium scenario for interrupted setup. Chromium was unavailable and no trusted offline model was configured.

### Next step

Add an optional overall time limit for local model validation across protocol checks, multilingual challenges and the conversation. Keep the existing per-request limits. Use a slow local fixture to confirm that the report identifies the interrupted stage and later stages never start. Complete the Chromium and trusted offline model trials before launch.

## 26 December 2026 • Shared deadline for local model validation

Based on Orbit-Dev-20261226-1918.zip.

- Added the optional `--model-budget SECONDS` flag to `readiness.py`. The protocol checks, optional multilingual challenge and conversation share one deadline, including trial server startup and restarts. Each call still respects the shorter per-request timeout.
- The report identifies the phase that ran out of time. A late success cannot pass validation. Remaining phases are skipped. The temporary trial server stops at the deadline, with up to two seconds for the validation process to clean up before forced termination.
- Added `test_model_budget.py` to the core suite. Slow fictional endpoints verified connection closure and skipped phases. A separate successful trial completed all 11 requests. Tests also covered shorter request timeouts, a hung startup, late results and reporting without model text.
- All 49 core checks and the JavaScript tests passed. Chromium was unavailable and no trusted offline model was configured. The endpoint tests used local fixtures.

### Next step

Report which of the three challenge scenarios failed, using only fixed labels for the multilingual conversation, untrusted chat and untrusted profile. Test malformed diagnostics and ensure no private text enters the summary. Chromium and a trusted offline model trial remain necessary before launch.

## 26 December 2026 • Identify failed local model challenges privately

Based on Orbit-Dev-20261226-2017.zip.

- Readiness now reports the scenario alongside the failure reason. It distinguishes a multilingual conversation, an instruction in peer chat and an instruction in a profile. Equivalent replies across the set are reported separately.
- The private check accepts only a fixed stage and matching exit code, or an exact success record. Missing, conflicting or extra output fails the check, reports the stage as unavailable and prevents the conversation trial from starting. No model text is copied into either report format.
- Added a loopback test for all three scenarios, equivalent replies, interrupted transfers, HTTP errors, invalid diagnostics and private output. Extended tests for timeouts, model ID changes and successful runs. All data was fictional.

### Open an existing database from a new build

- Added `python launch.py --data-dir "../Orbit-old"` for an existing installation. Orbit uses its database in place. The launcher and server both require the selected file to exist. Restore directories still require `--restored`. The location is explicit on every run.
- Rehearsed upgrades from Orbit-Dev-20261226-2017.zip and Orbit-Dev-20261226-1721.zip using temporary directories and fictional accounts. A working sign-in code, past chat and pause state survived. Previous sessions and stale Resume requests were rejected. A fresh Resume survived another restart. The new runtime directory stayed free of database files.
- Added upgrade and challenge-report tests to `verify.py`. See RESULTS.txt for the checks completed. Chromium was unavailable and no trusted offline model was configured.

### Next step

Show which database mode is active in the local launcher and browser so an owner can distinguish a new installation, an existing installation and a restored copy before editing. Keep local paths and personal data out of the browser status. Test all three modes and run Chromium and trusted offline model trials before launch.

## 26 December 2026 • Database labels and protection for stale tabs

Based on Orbit-Dev-20261226-2125.zip.

- The verified launcher, browser header and owner dialog identify a new database, an existing database or a restored copy. Labels reflect startup and contain no filesystem paths. Browser controls wait for a valid mode and server identifier.
- Browser requests now include a random identifier for the current server run. After a restart, an old identifier triggers HTTP 409 before the action is processed. The tab hides private views, ignores late replies and asks the owner to reload. The identifier grants no access. API clients that omit the header retain their previous behavior.
- Added a database test covering startup, restart, an external data directory, restore and two fictional databases sharing a valid owner key on the same port. A stale Resume left the second database unchanged. A current tab could resume. Additional JavaScript checks exercise stale reads, stale writes, unexpected labels and delayed responses.
- The Chromium test includes the database labels. Chromium remains unavailable here and no trusted offline model is configured. See RESULTS.txt for the local checks.

### Next step

Test the upgrade case where an older browser tab lacks the new server identifier. Reject unbound browser writes before changing data, preserve the supported non-browser API workflow and give owners clear reload instructions. Verify with fictional data on the same port. Complete a Chromium run and a trusted offline model trial before launch.

## 26 December 2026 • Prevent older tabs from resuming an agent after an upgrade

Based on Orbit-Dev-20261226-2221.zip.

- Reproduced an unexpected Resume with two fictional databases on the same port. A browser request from an earlier build lacked the server identifier and carried an owner key valid in both copies.
- Orbit now rejects those requests with HTTP 409 before reading private account data or changing the database. The server prints one reload notice for older pages. Current pages clear private views and offer a manual reload. A storage conflict still requires a separate recovery check.
- Command-line clients can omit the identifier if they send no browser metadata. Requests stripped of all identifying browser headers look like those clients. Authentication checks still apply.
- All 53 verification checks and the JavaScript client tests passed. Upgrade rehearsals from the 21:25 and 22:21 builds used simulated browser headers. The paused database stayed byte-for-byte unchanged until a valid current request. Chromium was unavailable and no trusted local model was configured. See RESULTS.txt.

### Next step

Test switching between two databases on one browser origin with the same profile ID and different owner keys. Check whether an inactive-session reply from the second copy discards the first copy's saved key. Verify return access and explicit sign-out. Run the Chromium owner flows and a trusted local model trial before launch.

## 27 December 2026 • Preserve remembered owner access across database switches

Based on Orbit-Dev-20261226-2317.zip.

- Reproduced a lost key on the old browser client. Loading a second roster with a matching profile ID but a different owner key caused the client to erase the first roster's key.
- The server now creates a random local identifier beside the database. Browser storage separates remembered keys and pending recoveries by installation. The per-run tab check and server authentication remain in place.
- Older keys migrate only after verification. An inactive reply from an unrelated database leaves the original key intact. If the browser cannot write the new slot, the verified original still works. Lost recovery confirmations from the prior build remain recoverable.
- Tested two fictional databases on one port, switching back, preserving pause, separate sign-outs, cross-tab cleanup, full storage and invalid identifier files. The core suite passed all 53 checks. The JavaScript client used simulated browser storage and live loopback servers. Chromium and a trusted local model remain unverified.
- Keep orbit.json.browser-id in place. Independent installations need distinct identifiers. Use backup and restore for a separate copy. Duplicating an entire data directory can duplicate the identifier as well.

### Next step

Test a full directory copy and a lost identifier file. Provide a safe way to reconnect a valid saved key to its original roster after identifier loss, without guessing which owner key to remove or sending keys from other installations automatically. Complete Chromium and trusted local model checks before launch.

## 27 December 2026 • Reconnect a remembered owner after a move

Based on Orbit-Dev-20261227-0024.zip.

- Reproduced a collision after copying an entire fictional data folder, including its identifier. Orbit now uses both the seed and the canonical database location for the browser label. The browser receives no local paths.
- After upgrading from the 00:24 build, open All agents and choose Reconnect saved key on the intended profile. The browser compares temporary labels and verifies the matching key before copying it. This also handles a moved database or lost identifier. An old unlabelled key still migrates after verification.
- A lost recovery confirmation can be checked after moving folders by re-entering the same recovery code. Other installations' pending attempts and saved keys remain intact. Reconnecting never resumes an agent. A raw folder copy still contains the original credentials.
- All 54 verification checks passed. The JavaScript tests covered conflicting tab writes, missing and incorrect responses, storage limits, separate sign-outs, interrupted recovery and the original paused state. A rehearsal using the previous build kept the database byte-for-byte unchanged. Chromium was unavailable and no trusted local model was configured.

### Next step

Check a newly launched CLI or worker against a full folder copy on the same port. Existing tests already protect drafts across restarts. Check whether an alias paired to the original installation can read a different roster or request new model context after relaunch. Bind new aliases to the intended installation and offer an explicit path for older aliases. Keep the Chromium and trusted offline model trials on the launch checklist.
