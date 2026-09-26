from aiogram.fsm.state import State, StatesGroup


class CreateProductVariant(StatesGroup):
    title = State()
    sku = State()
    price = State()
    cost = State()
    stock = State()
    photos = State()
    confirmation = State()


class CreateProduct(StatesGroup):
    title = State()
    slug = State()
    description = State()
    photos = State()
    confirmation = State()
