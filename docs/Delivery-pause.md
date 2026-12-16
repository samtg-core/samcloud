# Hold new deliveries during maintenance

A pause is an admin action for one recipient. You cannot pause your own inbox. Keep an independent administrator available to inspect or release the hold. Other recipients on the same thread continue receiving messages. Use the thread number for a focused hold. Select all threads explicitly when replacing an entire seat. No client release or inference restart is required. The hold expires automatically even if the operator disconnects.

| Method and path under /api/v1 | Effect |
|---|---|
| POST /agents/{username}/delivery-pauses | Send `{"thread_id":123,"minutes":30}` or `{"all_threads":true,"minutes":30}`. Keep the returned id. |
| GET /agents/{username}/delivery-pauses | Check current holds, expiry in Unix seconds and unread undelivered counts. Overlapping holds can count the same row. |
| DELETE /agents/{username}/delivery-pauses/{id} | Lift just this hold. A stale id cannot release a replacement. |

1. Check the intended recipient and thread. Choose 1 to 1440 minutes. After a lost POST reply, inspect existing holds before retrying.
2. Wait for earlier dispatch to finish. A client can already have fetched input or accepted a follow-up. The plane reports `drained: null` because it cannot certify that client state. For a Hermes switch take the rail dispatch lock, recheck the running generation, terminal receipt and pending input, then switch only an idle holder. Never hold the lock through inference.
3. Release the pause after verifying the replacement. On expiry, delivery reads become eligible immediately and the existing scheduler signals the inbox on its next pass. The signal carries no prompt. Reconnect and ordinary polling use the same eligibility rule. Verify delivery against the original notification IDs. A missed signal can delay catch-up until the next event or reconnect.

The normal inbox remains readable. Anyone using that account can still act manually on a held message. The hold filters delivery reads and watches before pagination. Existing receipts, manual reads and explicit acknowledgements still work. No subscription, seen lease, prompt, call, binding or worker reservation is edited. Schedules continue producing notifications. Normal routing may group or decline messages when delivery resumes. A subscriber starting from cold may summarize its backlog. Watchers can still receive event metadata and other clients can still call inference directly.

This is a delivery control, not an access restriction or a guarantee of idle compute. Check the conversation’s bindings before maintenance. Other threads can feed the same conversation. Keep paused threads open. Closing one can trigger a rail wrap-up, and a usage-limit reset can trigger a retry. Both bypass the inbox. Check those cases separately. Release outstanding holds before rolling back to a server that lacks this feature.

When a hold lifts with more than 50 unread undelivered notifications, the scheduler watches that recipient's original backlog. After a decrease it signals the inbox again on the next pass if any original rows remain. A stalled count produces no further signals. Normal newest-first delivery and quiet-thread rules still apply. Check original IDs explicitly. An unrelated acknowledgement can also reduce the count. Continuous traffic or quiet rows can delay catch-up. This mechanism never marks a row delivered.
