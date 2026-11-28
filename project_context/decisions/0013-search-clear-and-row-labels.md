# 0013. Restore the search intro on clear and label each result row

**Status** · Accepted  
**Recorded** · 2026-11-22

## Context

The search field moves to the top on focus to make room for results on phones. Result types need to stay visible as each row scrolls into view.

## Decision

When clearing the query, dismiss the keyboard and animate the intro and field back into their starting positions. Show the results in one scrollable list and label each row’s subtitle as Song, Album, EP, or Artist.

## Consequences

Rows identify themselves as listeners scroll. Flutter displays the server’s global order as described in [0016](0016-globally-ranked-search.md).

## References

[Mobile-up design](0011-mobile-up-client.md) · [Client plan](../../project_plan/flutter-client.md) · [Client standards](../../standards/components/client.md) · [Search contract](../../contracts/search/README.md)
