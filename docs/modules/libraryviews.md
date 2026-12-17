# Saved Views and contributors

**Extras → Collections → Saved Views** stores up to seven named filters on the SD card. Choose a
genre, decade, file format or listening-history filter, individually or together. Open a saved
view and tap **View Songs** to run it against the current local library. Recently Played uses
the same list as the existing library view. Settings → Main Menu can put **Saved Views** on the
main menu for quick access.

To browse by contributor, run `uv run --script tools/credits.py /path/to/card` on the computer,
then open **Get Info** on a tagged local song and tap a contributor. The script reads lyricist,
producer, performer, engineer, arranger and conductor tags, including supported ID3 people
frames. Re-run it after changing tags or music files. It writes the index under
`.m1plus/credits` and leaves the music files intact.

`patch/libraryviews.c` checks exact track paths and contributor identities when reading the
bounded card indexes. Both features pass matching local scan records to Songs and use its normal
queue controls. Saved filters are stored as a small, versioned, atomically replaced SD file.

**Delete View** asks nothing: the view leaves the list at once and the Undo toast shows
([UI rules](ui-rules.md) "Confirm dialog"). The file is written only when the toast ends without Undo;
the commit reads the file again and removes the record equal to the deleted view (names are unique),
wherever it is now. Undo puts the view back in its slot. Any row tap on the page first commits a waiting
delete, because every edit compares the page with the file. Under the kill switch Delete View asks
"Delete this saved view?" as before.
