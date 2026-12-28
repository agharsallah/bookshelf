/** The A–Z row of a word list: a link to each letter that has words, the others greyed out. */
import { ALPHABET, type Letter } from './listing';
import styles from './Glossary.module.css';

export const letterId = (letter: string) => `glossary-${letter === '#' ? 'other' : letter.toLowerCase()}`;

export function LetterIndex({ present }: { present: ReadonlySet<Letter> }) {
  return (
    <nav aria-label="Jump to a letter">
      <ol className={styles.letters}>
        {ALPHABET.map((letter) => (
          <li key={letter}>
            {present.has(letter) ? (
              <a href={`#${letterId(letter)}`}>{letter}</a>
            ) : (
              <span aria-disabled="true" title={`No terms under ${letter}`}>
                {letter}
              </span>
            )}
          </li>
        ))}
      </ol>
    </nav>
  );
}
