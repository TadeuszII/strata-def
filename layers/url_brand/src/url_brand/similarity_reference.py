## Jaro similarity above which Jaro-Winkler adds the bonus for a common prefix.
WINKLER_BOOST_THRESHOLD = 0.7


#### Counts the fewest single-character edits that turn one string into another.
#### Needs a, b: the two strings; any characters, compared as Unicode code points.
#### Fills the classic dynamic-programming table row by row, keeping only the previous row:
#### cell j of the row for a[:i] is the distance between a[:i] and b[:j]; each cell takes the
#### cheapest of insertion, deletion and substitution (free when the characters are equal).
#### Returns the Levenshtein distance, 0 for equal strings.
def levenshtein_distance(a: str, b: str) -> int:
    ## Distances from the empty prefix of a to every prefix of b: j insertions each.
    previous = list(range(len(b) + 1))
    ### Extend the prefix of a by one character at a time.
    for i, char_a in enumerate(a, start=1):
        ## Distances from a[:i] to every prefix of b; turning a[:i] into "" takes i deletions.
        current = [i]
        ### Extend the prefix of b by one character at a time.
        for j, char_b in enumerate(b, start=1):
            ## Cost of turning char_a into char_b: 0 when they are equal, 1 otherwise.
            substitution_cost = 0 if char_a == char_b else 1
            current.append(
                min(
                    # Insert char_b.
                    current[j - 1] + 1,
                    # Delete char_a.
                    previous[j] + 1,
                    # Substitute char_a with char_b, or keep it when equal.
                    previous[j - 1] + substitution_cost,
                )
            )
        previous = current
    return previous[-1]


#### Counts the fewest edits that turn one string into another when swapping two adjacent
#### characters also counts as one edit.
#### Needs a, b: the two strings; any characters, compared as Unicode code points.
#### Uses the unrestricted Damerau-Levenshtein algorithm of Lowrance and Wagner: the table has
#### an extra border row and column holding a value larger than any distance, and for each
#### cell it remembers the last row where the current character of b appeared in a and the
#### last column in this row where the characters matched; a transposition then jumps back to
#### that pair and pays for the characters skipped between them. Unlike the restricted
#### version, a substring may be edited again after the swap (ca -> abc is 2, not 3).
#### Returns the Damerau-Levenshtein distance, 0 for equal strings.
def damerau_levenshtein_distance(a: str, b: str) -> int:
    ## Value larger than any possible distance, used for the border cells.
    infinity = len(a) + len(b)
    ## For every character, the last row (1-based position in a) where it appeared; 0 if never.
    last_row_of_char: dict[str, int] = {}
    # table[i + 1][j + 1] is the distance between a[:i] and b[:j]; row and column 0 are borders.
    ## Distance table with the extra border row and column.
    table = [[infinity] * (len(b) + 2) for _ in range(len(a) + 2)]
    ### Fill the first real column: turning a[:i] into "" takes i deletions.
    for i in range(len(a) + 1):
        table[i + 1][1] = i
    ### Fill the first real row: turning "" into b[:j] takes j insertions.
    for j in range(len(b) + 1):
        table[1][j + 1] = j

    ### Extend the prefix of a by one character at a time.
    for i in range(1, len(a) + 1):
        ## Last column in this row where a[i - 1] matched a character of b; 0 if none yet.
        last_match_col = 0
        ### Extend the prefix of b by one character at a time.
        for j in range(1, len(b) + 1):
            ## Last row where the current character of b appeared in a.
            k = last_row_of_char.get(b[j - 1], 0)
            ## Last column of a match in this row, before this cell.
            col = last_match_col
            ## Cost of turning a[i - 1] into b[j - 1]: 0 when they are equal, 1 otherwise.
            substitution_cost = 1
            ### The characters are equal: substitution is free and this column is the new match.
            if a[i - 1] == b[j - 1]:
                substitution_cost = 0
                last_match_col = j
            table[i + 1][j + 1] = min(
                # Substitute, or keep the character when equal.
                table[i][j] + substitution_cost,
                # Insert b[j - 1].
                table[i + 1][j] + 1,
                # Delete a[i - 1].
                table[i][j + 1] + 1,
                # Swap the pair found at (k, col), deleting the characters of a between k and
                # i and inserting the characters of b between col and j.
                table[k][col] + (i - k - 1) + 1 + (j - col - 1),
            )
        last_row_of_char[a[i - 1]] = i
    return table[len(a) + 1][len(b) + 1]


#### Measures how alike two strings are by the characters they share near the same position.
#### Needs a, b: the two strings; any characters, compared as Unicode code points.
#### Two characters match when they are equal and their positions differ by at most
#### max(0, max(len) // 2 - 1); each character matches at most once, scanning a left to right and
#### taking the first free match in b. The matched characters of a and of b, each read in
#### order, are compared; half the number of positions where they differ, rounded down, is
#### the number of transpositions t (rounding down as RapidFuzz and most libraries do; it only
#### matters when an odd number of positions differ). With m matches the result is
#### (m/len(a) + m/len(b) + (m - t)/m) / 3.
#### Returns a float in [0, 1]: 1.0 for equal strings (also two empty ones), 0.0 when nothing
#### matches or exactly one string is empty.
def jaro_similarity(a: str, b: str) -> float:
    ### Both strings are empty: treat them as equal.
    if not a and not b:
        return 1.0
    ### Exactly one string is empty: nothing can match.
    if not a or not b:
        return 0.0
    ## Largest allowed distance between positions of matching characters, never negative.
    window = max(0, max(len(a), len(b)) // 2 - 1)
    ## Whether each character of a has a match.
    matched_a = [False] * len(a)
    ## Whether each character of b is already taken by a match.
    matched_b = [False] * len(b)
    ## Number of matching characters.
    matches = 0
    ### Look for a match for every character of a.
    for i, char_a in enumerate(a):
        ## First position of b inside the window around i.
        start = max(0, i - window)
        ## Position of b just after the window around i.
        end = min(len(b), i + window + 1)
        ### Scan the window in b from left to right.
        for j in range(start, end):
            ### The character of b is free and equal: pair them and stop scanning.
            if not matched_b[j] and b[j] == char_a:
                matched_a[i] = True
                matched_b[j] = True
                matches += 1
                break
    ### No character matched: the strings have nothing in common.
    if matches == 0:
        return 0.0
    ## Matched characters of a, in order.
    order_a = [char for char, used in zip(a, matched_a, strict=True) if used]
    ## Matched characters of b, in order.
    order_b = [char for char, used in zip(b, matched_b, strict=True) if used]
    ## Number of transpositions: half the positions where the two orders differ, rounded down.
    transpositions = sum(x != y for x, y in zip(order_a, order_b, strict=True)) // 2
    return (matches / len(a) + matches / len(b) + (matches - transpositions) / matches) / 3


#### Measures how alike two strings are, rewarding a common beginning.
#### Needs a, b: the two strings; prefix_weight: bonus per common leading character, from 0
#### to 1 / max_prefix so the result stays at most 1; max_prefix: most leading characters
#### counted, a non-negative int.
#### Computes the Jaro similarity; when it is above WINKLER_BOOST_THRESHOLD, counts the common
#### leading characters (at most max_prefix) and moves the result towards 1 by
#### prefix * prefix_weight of the remaining gap.
#### Returns a float in [0, 1], never below the Jaro similarity.
def jaro_winkler_similarity(
    a: str, b: str, prefix_weight: float = 0.1, max_prefix: int = 4
) -> float:
    ## Jaro similarity of the two strings.
    jaro = jaro_similarity(a, b)
    ### The strings are too different: no bonus for the prefix.
    if jaro <= WINKLER_BOOST_THRESHOLD:
        return jaro
    ## Number of equal leading characters, at most max_prefix.
    prefix = 0
    ### Compare the leading characters pairwise until the first difference or the limit.
    for char_a, char_b in zip(a[:max_prefix], b[:max_prefix], strict=False):
        ### The characters differ: the common prefix ends here.
        if char_a != char_b:
            break
        prefix += 1
    return jaro + prefix * prefix_weight * (1 - jaro)


#### Turns an edit distance into a similarity relative to the length of the strings.
#### Needs distance: edit distance between a and b, a non-negative int at most
#### max(len(a), len(b)); a, b: the two compared strings.
#### Divides the distance by the length of the longer string and subtracts it from 1, so one
#### edit weighs more in a short name (easy / etsy) than in a long one (microsoft /
#### micr0soft).
#### Returns a float in [0, 1]; 1.0 for two empty strings.
def normalized_similarity(distance: int, a: str, b: str) -> float:
    ## Length of the longer string.
    longest = max(len(a), len(b))
    ### Both strings are empty: they are equal.
    if longest == 0:
        return 1.0
    return 1 - distance / longest
