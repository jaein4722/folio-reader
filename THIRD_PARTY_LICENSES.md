# Third-party code

Code adapted from other projects, with where it is used and under which licence. Each place in the source
also carries a comment naming the project and the file it follows.

## BabelDOC

- Project: BabelDOC, <https://github.com/funstory-ai/BabelDOC> (version read: 0.8.1, commit 6a985f5)
- Copyright: the BabelDOC authors (funstory.ai)
- Licence: GNU Affero General Public License v3.0, the same licence as Snowlit
- Used in the translated PDF (logic ported to Python; no BabelDOC code is shipped or imported):
  - `backend/snowlit/paragraphs.py`: printed rows from glyph bands (`paragraph_finder.rs`, `split_lines`);
    math symbols and Greek letters count as formula in any font (`formular_helper.py`,
    `is_formulas_start_char`).
  - `backend/snowlit/tr_pdf.py`: line-breaking punctuation lists, i.e. characters that cannot start or end a
    line (`typesetting.rs`); measuring an unbreakable run of units before wrapping (`typesetting.rs`,
    `width_before`); fraction bars and radical overlines as part of their formula (`styles_and_formulas.rs`,
    `assign_elements`); one text size per page at the most common scale, weighted by characters
    (`typesetting.rs`, `preprocess`).
  - `backend/snowlit/ai/features.py`: dropping formula markers and tags that the model invented
    (`ordinary.rs`, `parse_output`).
