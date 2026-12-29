-- Books added as they are, and the category a person shelves a document under.
--
--   as_is     its AI steps wait until a person starts them (`app/pipeline/as_is.py`): it is
--             parsed, readable and searchable, and nothing that needs a model is queued for it.
--   category  the shelf section a person chose. It wins over the theme the library card names
--             (`app/pipeline/catalogue.py`); null leaves the card's.
alter table documents add column as_is boolean not null default false;
alter table documents add column category text
  check (category = btrim(category) and length(category) between 1 and 48);
