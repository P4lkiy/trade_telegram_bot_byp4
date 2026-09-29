from aiogram.fsm.state import State, StatesGroup


class SearchProduct(StatesGroup):
    query = State()
    results = State()


class SearchOrder(StatesGroup):
    query = State()


class SearchAccessCode(StatesGroup):
    query = State()


class CustomAnalytics(StatesGroup):
    start_date = State()
    end_date = State()


class EditProduct(StatesGroup):
    title = State()
    description = State()


class EditProductImage(StatesGroup):
    add = State()
    replace = State()
    position = State()


class EditProductVariant(StatesGroup):
    title = State()
    sku = State()
    price = State()
    cost = State()
    stock = State()
    stock_reason = State()
    photo = State()
    replace_photo = State()
    image_position = State()


class CreateDeliveryMethod(StatesGroup):
    code = State()
    kind = State()
    title = State()
    description = State()
    price = State()
    confirmation = State()


class EditTrackingNumber(StatesGroup):
    value = State()


class EditDeliveryMethod(StatesGroup):
    value = State()
