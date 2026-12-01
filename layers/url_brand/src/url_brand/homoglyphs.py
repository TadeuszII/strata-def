import unicodedata

from strata_def_core.resources import load_confusables


#### Computes the confusable skeleton of a text exactly as defined in UTS #39 (section 4).
#### Needs text: any Unicode string; the confusables data from load_confusables().
#### Converts the text to NFD, replaces every character with its prototype from the
#### confusables data (a character without an entry stays as it is) and converts the result
#### to NFD again. Two strings are visually confusable when their skeletons are equal; the
#### skeleton of a plain ASCII word need not be the word itself ("m" becomes "rn"), so
#### skeletons are compared only with other skeletons.
#### Returns the skeleton string.
def skeleton(text: str) -> str:
    ## Prototype of every confusable character.
    prototypes = load_confusables()
    ## Characters of the text replaced with their prototypes.
    mapped = "".join(prototypes.get(char, char) for char in unicodedata.normalize("NFD", text))
    return unicodedata.normalize("NFD", mapped)


#### Computes the skeleton used to compare domain names.
#### Needs text: a domain name or one of its labels, in Unicode form (not punycode).
#### Lowercases the text, takes its UTS #39 skeleton and lowercases the result. Domain names
#### ignore letter case, while some prototypes in confusables.txt are capital letters (digit
#### zero maps to capital "O", although small "o" is its own prototype), so without the final
#### lowercasing "micr0soft" and "microsoft" would get different skeletons; lowercasing first
#### keeps a capital letter from reaching a prototype that differs from that of its small
#### form (capital "I" maps to small "l", small "i" has no entry).
#### Returns the lowercase skeleton string.
def domain_skeleton(text: str) -> str:
    return skeleton(text.lower()).lower()
