# 0033. Share release-group covers between songs and albums

**Accepted · 2026-11-29**

Choose the artwork edition using the existing status, date and MBID rules. In the same snapshot, resolve its release-group MBID. Store the mapping once per edition and generation, then look it up after search has selected its winning hits. Keep the optional edition field for older clients and allow older generations to omit the new mapping.

Flutter uses the release-group thumbnail URL for both the recording and its album when they share that group. Legacy song payloads can still use the edition URL. Use the existing icon if the selected thumbnail fails. A recording can appear in several groups, so its thumbnail matches the group of the chosen edition.

The independent mapping can be added to a running candidate from its verified snapshot without replaying recording COPY or rebuilding search documents.

[Original edition selection](0015-release-artwork.md) · [Client plan](../../project_plan/flutter-client.md) · Search contract (`contracts/search/README.md` at `23cbd88`)
