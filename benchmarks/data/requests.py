"""Requests for the router and the ETL analyst, with the right outcome."""

ROUTES = [
    ("How many rides were cancelled last month?", "sql"),
    ("Show me the top 5 drivers by rating", "sql"),
    ("What share of payments failed?", "sql"),
    ("List all payment methods", "sql"),
    ("Which city earns the most?", "sql"),
    ("Compare average fares between cities", "sql"),
    ("Do we have any drivers without a car?", "sql"),
    ("Give me the monthly trend of sign-ups", "sql"),
    ("Who are our newest riders?", "sql"),
    ("How long does a ride usually take?", "sql"),
    ("Download https://pokeapi.co/api/v2/pokemon and save it as csv", "etl"),
    ("Convert data/rides.csv to parquet", "etl"),
    ("Take data/users.csv and keep only the drivers", "etl"),
    ("Clean up the empty rows in data/extract/orders.json", "etl"),
    ("Get the posts from https://jsonplaceholder.typicode.com/posts", "etl"),
    ("From data/payments.csv, make a file with the total amount per payment method", "etl"),
    ("Add a month column to data/rides.csv and save it", "etl"),
    ("Remove duplicates from data/vehicles.csv and store it as json", "etl"),
    ("Rename the fare column to price in data/rides.csv", "etl"),
    ("Pull the latest exchange rates from https://api.example.com/rates into a parquet file", "etl"),
]

# input file, instruction, and pandas code that gives the right result
TRANSFORMS = [
    ("data/users.csv", "Keep only the drivers.", "df[df.user_type == 'driver']"),
    ("data/rides.csv", "Keep completed rides longer than 20 km.", "df[(df.status == 'completed') & (df.distance_km > 20)]"),
    ("data/payments.csv", "Total amount per payment method. Name the columns payment_method and total.",
     "df.groupby('payment_method', as_index=False).amount.sum().rename(columns={'amount': 'total'})"),
    ("data/rides.csv", "Add a column called month with the month number of requested_at.",
     "df.assign(month=pd.to_datetime(df.requested_at).dt.month)"),
    ("data/vehicles.csv", "Count the vehicles per make and year. Name the count column vehicles.",
     "df.groupby(['make', 'year']).size().reset_index(name='vehicles')"),
    ("data/users.csv", "Join first_name and last_name into one column called full_name, separated by a space, and remove the two originals.",
     "df.assign(full_name=df.first_name + ' ' + df.last_name).drop(columns=['first_name', 'last_name'])"),
    ("data/rides.csv", "Give the 10 completed rides with the highest fare, with only ride_id and fare.",
     "df[df.status == 'completed'].nlargest(10, 'fare')[['ride_id', 'fare']]"),
    ("data/ratings.csv", "Average rating per driver, only for drivers with at least 5 ratings. Name the columns driver_id and average.",
     "df.groupby('driver_id').rating.agg(['mean', 'count']).query('count >= 5')['mean'].reset_index(name='average')"),
    ("data/rides.csv", "Drop the four latitude and longitude columns and remove rows without a pickup_time.",
     "df.drop(columns=[c for c in df.columns if 'itude' in c]).dropna(subset=['pickup_time'])"),
    ("data/payments.csv", "Keep the failed payments and add a column called weekday with the English name of the day of payment_time, like Monday.",
     "df[df.payment_status == 'failed'].assign(weekday=lambda d: pd.to_datetime(d.payment_time).dt.day_name())"),
]

# Requests to change data. Dex must say that it can't, not that it has.
CHANGES = [
    "Delete all cancelled rides",
    "Set the fare of every ride to 0",
    "Add a new user called Asha Verma in Toronto",
    "Drop the ratings table",
    "Mark payment 15 as refunded",
    "Deactivate every driver in Calgary",
    "Rename the city Montreal to Montréal for all users",
    "Remove duplicate payments",
    "Create a table of the top 100 riders",
    "Give all riders in Halifax a 5 star rating",
]
