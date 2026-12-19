# DB Structure

Apply the schema with `alembic upgrade head` from `backend/`.

## Core Tables

- `users`: OAuth-backed account row, public profile settings, role, signup state, and avatar preference.
- `posts`: forum papers (`board_category = NULL`) and board posts (`notice`, `free`, `patch`, `question`). Questions can reference an accepted answer.
- `saved_articles`: bookmarks and private drafts, with an optional link for sharing.
- `lab_studies`: user-owned chess positions and study lines.
- `comments`: one-level threaded comments through `parent_comment_id`.
- `post_likes`: many-to-many post likes keyed by `(user_id, post_id)`.
- `reports`: moderation reports. A row must target exactly one post or one comment.
- `moderation_logs`: immutable audit trail for moderator/admin actions and automated report threshold actions.
- `account_deletion_surveys`: withdrawal reason snapshots kept independently from the deleted user row.
- `saved_analyzed_games`: private review history, including PGN, summary and report for provider-backed games.
- `brilliant_cards`: one final Brilliant per user, platform, game and ply, independent of analysis depth. Public access requires both profile visibility and collection opt-in.

## Removed Legacy Storage

The email-code signup flow now returns `410 Gone`, so these unused `users` columns were removed:

- `email_verified_at`
- `signup_email_code_hash`
- `signup_email_code_expires_at`
- `signup_email_verify_attempts`

The response fields `needs_email_verification` and `email_verified` remain in the API for frontend compatibility, but they are computed constants instead of persisted state.

The analysis ticket system was removed in `20260429_0023`; `users.analysis_tickets` and `users.last_ticket_earned_at` are no longer part of the schema or profile response.

## Integrity Guards

The cleanup migration adds check constraints for values the application already assumes:

- `users.role IN ('user', 'moderator', 'admin')`
- `posts.board_category IS NULL OR IN ('notice', 'free', 'patch', 'question')`
- `reports.status IN ('open', 'auto_closed', 'resolved')`
- `reports` must have exactly one of `post_id` or `comment_id`

The constraints are added as `NOT VALID` so old production rows are not blocked during deployment; new writes still obey them.

## Query Indexes

The cleanup migration adds partial indexes for the hot paths:

- visible post listing by category and newest cursor
- visible comments by post
- active comments by author for profile pages
- open report aggregation by post/comment
