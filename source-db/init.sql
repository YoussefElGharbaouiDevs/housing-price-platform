-- Operational database of a fictional listing site. Debezium reads its changes.
CREATE TABLE listings (
    id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    status      text NOT NULL DEFAULT 'for_sale' CHECK (status IN ('for_sale', 'sold')),
    price       numeric(12, 2) NOT NULL CHECK (price > 0),
    bedrooms    int NOT NULL,
    bathrooms   int NOT NULL,
    sqft        int NOT NULL,
    city        text NOT NULL,
    state       text NOT NULL,
    zip_code    text NOT NULL,
    created_at  timestamptz NOT NULL DEFAULT now(),
    updated_at  timestamptz NOT NULL DEFAULT now()
);

-- Send the old row too, so a price change shows both prices and a delete shows the home
ALTER TABLE listings REPLICA IDENTITY FULL;
