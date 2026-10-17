import {
  createContext,
  createElement,
  useContext,
  useMemo,
  type ReactNode,
} from 'react'
import type { PaymentMethod } from './types'

export const appLanguages = ['ru', 'uk', 'en', 'de'] as const
export type AppLanguage = (typeof appLanguages)[number]

export const languageOptions: ReadonlyArray<{
  code: AppLanguage
  label: string
}> = [
  { code: 'ru', label: 'Русский' },
  { code: 'uk', label: 'Українська' },
  { code: 'en', label: 'English' },
  { code: 'de', label: 'Deutsch' },
]

type Messages = {
  loadedProducts: string
  itemUnavailable: string
  checkoutConflict: string
  removeItem: string
  resumeCheckout: string
  retryCheckout: string
  checkoutUncertain: string
  closeCheckoutPrompt: string
  keepEditing: string
  orderDetails: string
  orderState: string
  orderItems: string
  refresh: string
  loadMoreOrders: string
  orderUpdatedAt: string
  deliveryPending: string
  deliveryReady: string
  deliveryShipped: string
  deliveryDelivered: string
  deliveryCanceled: string
  paymentPending: string
  paymentFailed: string
  paymentCanceled: string
  refunded: string
  connectingStore: string
  telegramRequiredTitle: string
  telegramRequiredDescription: string
  loginFailed: string
  checkingAccess: string
  profileFailed: string
  retry: string
  blockedTitle: string
  blockedDescription: string
  agePendingTitle: string
  agePendingDescription: string
  ageRejectedTitle: string
  ageRejectedDescription: string
  accessCode: string
  accessCodeDescription: string
  code: string
  codePlaceholder: string
  invalidAccessCode: string
  activate: string
  activatingAccess: string
  updatingCart: string
  clearingCart: string
  savingLanguage: string
  savingNotifications: string
  creatingOrder: string
  creatingPayment: string
  greeting: string
  personalShop: string
  openCart: string
  closeNotice: string
  catalog: string
  home: string
  cart: string
  orders: string
  settings: string
  account: string
  accountDescription: string
  accountSection: string
  notifications: string
  notificationsDescription: string
  addToHomeScreen: string
  homeScreenDescription: string
  homeScreenAdded: string
  homeScreenAddedDescription: string
  homeScreenPrompt: string
  homeScreenFailed: string
  helpSection: string
  support: string
  supportDescription: string
  feedback: string
  feedbackDescription: string
  language: string
  orderNotifications: string
  orderNotificationsDescription: string
  notificationsSaved: string
  supportUnavailable: string
  feedbackUnavailable: string
  interfaceLanguage: string
  interfaceLanguageDescription: string
  languageSaved: string
  devices: string
  collection: string
  collectionDescription: string
  browseCatalog: string
  allProducts: string
  inStock: string
  outOfStock: string
  inCart: string
  unavailable: string
  back: string
  close: string
  variant: string
  remaining: string
  price: string
  addAnother: string
  addToCart: string
  loadingCatalog: string
  catalogEmpty: string
  catalogEmptyDescription: string
  loadingCart: string
  cartItems: string
  clear: string
  cartEmpty: string
  cartEmptyDescription: string
  decreaseQuantity: string
  increaseQuantity: string
  checkout: string
  checkoutTitle: string
  delivery: string
  loadingDelivery: string
  recipient: string
  name: string
  phone: string
  address: string
  payment: string
  crypto: string
  cryptoDescription: string
  cash: string
  cashDescription: string
  total: string
  confirmOrder: string
  history: string
  loadingOrders: string
  ordersEmpty: string
  ordersEmptyDescription: string
  order: string
  orderCreatedAt: string
  trackingNumber: string
  goToPayment: string
  imageUnavailable: string
  productPhotos: string
  previousPhoto: string
  nextPhoto: string
  photoPosition: string
  searchProducts: string
  clearSearch: string
  availabilityFilter: string
  allFilter: string
  sortProducts: string
  sortDefault: string
  sortPriceAsc: string
  sortPriceDesc: string
  sortName: string
  noSearchResults: string
  noSearchResultsDescription: string
  resetFilters: string
  loadMoreProducts: string
  fromPrice: string
  openProduct: string
  openPhoto: string
  zoomIn: string
  zoomOut: string
  loadingPhoto: string
  photoViewerLoadError: string
  sessionExpired: string
  accessNotConfirmed: string
  tooManyAttempts: string
  serviceUnavailable: string
  unknownError: string
  chooseDelivery: string
  recipientRequired: string
  phoneRequired: string
  addressRequired: string
  pendingReview: string
  awaitingPayment: string
  awaitingCashConfirmation: string
  paid: string
  confirmed: string
  fulfilled: string
  canceled: string
  expired: string
}

const messages: Record<AppLanguage, Messages> = {
  ru: {
    itemUnavailable:
      'Товар или выбранное количество больше недоступны. Обнови корзину и скорректируй количество.',
    checkoutConflict:
      'Состав корзины или условия доставки изменились. Проверь обновлённые данные перед оформлением.',
    loadedProducts: 'Загружено товаров: {count}',
    removeItem: 'Удалить товар',
    resumeCheckout: 'Продолжить оформление',
    retryCheckout: 'Проверить и повторить заказ',
    checkoutUncertain:
      'Результат предыдущей попытки неизвестен. Проверь его повтором заказа. Изменение корзины временно недоступно; повтор не создаст второй заказ.',
    closeCheckoutPrompt:
      'Закрыть оформление? Введённые данные сохранятся до закрытия приложения.',
    keepEditing: 'Продолжить ввод',
    orderDetails: 'Детали заказа',
    orderState: 'Статус заказа',
    orderItems: 'Состав заказа',
    refresh: 'Обновить',
    loadMoreOrders: 'Загрузить ещё заказы',
    orderUpdatedAt: 'Обновлено: {date}',
    deliveryPending: 'Ожидает подготовки',
    deliveryReady: 'Готов к выдаче',
    deliveryShipped: 'Отправлен',
    deliveryDelivered: 'Доставлен',
    deliveryCanceled: 'Доставка отменена',
    paymentPending: 'Оплата не подтверждена',
    paymentFailed: 'Ошибка оплаты',
    paymentCanceled: 'Оплата отменена',
    refunded: 'Возвращена',
    connectingStore: 'Подключаем магазин',
    telegramRequiredTitle: 'Открой магазин в Telegram',
    telegramRequiredDescription: 'Для входа нужна защищённая сессия Telegram.',
    loginFailed: 'Не удалось войти',
    checkingAccess: 'Проверяем доступ',
    profileFailed: 'Не удалось получить профиль',
    retry: 'Повторить',
    blockedTitle: 'Доступ ограничен',
    blockedDescription:
      'Обратись к администратору, чтобы уточнить статус доступа.',
    agePendingTitle: 'Проверка возраста',
    agePendingDescription:
      'Код принят. После подтверждения доступа каталог откроется автоматически.',
    ageRejectedTitle: 'Доступ не подтверждён',
    ageRejectedDescription: 'Для уточнения статуса обратись к администратору.',
    accessCode: 'Код доступа',
    accessCodeDescription:
      'Введи персональный код, который выдал администратор.',
    code: 'Код',
    codePlaceholder: 'XXXX-XXXX-XXXX',
    invalidAccessCode: 'Введи код доступа полностью',
    activate: 'Активировать',
    activatingAccess: 'Проверяем код доступа',
    updatingCart: 'Обновляем корзину',
    clearingCart: 'Очищаем корзину',
    savingLanguage: 'Сохраняем язык',
    savingNotifications: 'Сохраняем настройки уведомлений',
    creatingOrder: 'Создаём заказ',
    creatingPayment: 'Подготавливаем оплату',
    greeting: 'Привет, {name}',
    personalShop: 'Личный магазин',
    openCart: 'Открыть корзину',
    closeNotice: 'Закрыть уведомление',
    catalog: 'Каталог',
    home: 'Главная',
    cart: 'Корзина',
    orders: 'Заказы',
    settings: 'Настройки',
    account: 'Аккаунт',
    accountDescription: 'Язык и параметры профиля',
    accountSection: 'Профиль',
    notifications: 'Уведомления',
    notificationsDescription: 'Статусы заказов, оплаты и доставки',
    addToHomeScreen: 'На главный экран',
    homeScreenDescription: 'Добавить значок VEYRO на телефон',
    homeScreenAdded: 'Значок уже добавлен',
    homeScreenAddedDescription: 'VEYRO на главном экране телефона',
    homeScreenPrompt: 'Подтвердите добавление в окне Telegram.',
    homeScreenFailed: 'Не удалось открыть окно добавления. Попробуйте ещё раз.',
    helpSection: 'Помощь',
    support: 'Связь с поддержкой',
    supportDescription: 'Поможем с заказом или оплатой',
    feedback: 'Оставить отзыв',
    feedbackDescription: 'Расскажи, что можно улучшить',
    language: 'Язык',
    orderNotifications: 'Уведомления о заказах',
    orderNotificationsDescription:
      'Изменения статуса заказа, оплаты и доставки',
    notificationsSaved: 'Настройки уведомлений обновлены',
    supportUnavailable: 'Ссылка на поддержку пока не настроена',
    feedbackUnavailable: 'Ссылка для отзывов пока не настроена',
    interfaceLanguage: 'Язык интерфейса',
    interfaceLanguageDescription:
      'Изменение сохранится для следующих открытий Mini App.',
    languageSaved: 'Язык интерфейса обновлён',
    devices: 'Устройства',
    collection: 'Коллекция',
    collectionDescription: 'Всё начинается с деталей.',
    browseCatalog: 'Смотреть каталог',
    allProducts: 'Все товары',
    inStock: 'В наличии',
    outOfStock: 'Нет в наличии',
    inCart: 'В корзине: {quantity}',
    unavailable: 'Недоступно',
    back: 'Назад',
    close: 'Закрыть',
    variant: 'Вариант',
    remaining: 'Осталось: {quantity}',
    price: 'Цена',
    addAnother: 'Ещё один',
    addToCart: 'В корзину',
    loadingCatalog: 'Загружаем каталог',
    catalogEmpty: 'Каталог пока пуст',
    catalogEmptyDescription: 'Новые позиции появятся здесь после публикации.',
    loadingCart: 'Загружаем корзину',
    cartItems: 'Товары',
    clear: 'Очистить',
    cartEmpty: 'Корзина пуста',
    cartEmptyDescription: 'Выбери вариант в каталоге, и он появится здесь.',
    decreaseQuantity: 'Уменьшить количество',
    increaseQuantity: 'Увеличить количество',
    checkout: 'Оформить заказ',
    checkoutTitle: 'Оформление',
    delivery: 'Доставка',
    loadingDelivery: 'Загружаем способы доставки',
    recipient: 'Получатель',
    name: 'Имя',
    phone: 'Телефон',
    address: 'Адрес',
    payment: 'Оплата',
    crypto: 'Криптовалюта',
    cryptoDescription: 'Оплата после подтверждения заказа',
    cash: 'Наличные',
    cashDescription: 'Подтверждаются администратором',
    total: 'Итого',
    confirmOrder: 'Подтвердить заказ',
    history: 'История',
    loadingOrders: 'Загружаем заказы',
    ordersEmpty: 'Заказов пока нет',
    ordersEmptyDescription: 'Оформленные заказы и их статусы появятся здесь.',
    order: 'Заказ {id}',
    orderCreatedAt: 'Оформлен: {date}',
    trackingNumber: 'Трек-номер: {number}',
    goToPayment: 'Перейти к оплате',
    imageUnavailable: 'изображение недоступно',
    productPhotos: 'Фотографии: {title}',
    previousPhoto: 'Предыдущее фото',
    nextPhoto: 'Следующее фото',
    photoPosition: 'Фото {current} из {total}',
    searchProducts: 'Поиск товаров и вариантов',
    clearSearch: 'Очистить поиск',
    availabilityFilter: 'Наличие товаров',
    allFilter: 'Все',
    sortProducts: 'Порядок товаров',
    sortDefault: 'По умолчанию',
    sortPriceAsc: 'Сначала дешевле',
    sortPriceDesc: 'Сначала дороже',
    sortName: 'По названию',
    noSearchResults: 'Ничего не найдено',
    noSearchResultsDescription: 'Попробуй другое название или измени фильтр.',
    resetFilters: 'Сбросить фильтры',
    loadMoreProducts: 'Загрузить ещё',
    fromPrice: 'от {price}',
    openProduct: 'Открыть товар: {title}',
    openPhoto: 'Открыть фото {current}',
    zoomIn: 'Увеличить',
    zoomOut: 'Уменьшить',
    loadingPhoto: 'Загружаем фотографию',
    photoViewerLoadError:
      'Не удалось открыть просмотр фото. Обнови приложение и попробуй снова.',
    sessionExpired: 'Сессия истекла. Открой Mini App заново.',
    accessNotConfirmed: 'Доступ к этому действию пока не подтверждён.',
    tooManyAttempts: 'Слишком много попыток. Подожди немного.',
    serviceUnavailable: 'Сервис временно недоступен. Повтори позже.',
    unknownError: 'Что-то пошло не так. Повтори попытку.',
    chooseDelivery: 'Выбери способ доставки',
    recipientRequired: 'Укажи получателя',
    phoneRequired: 'Укажи телефон',
    addressRequired: 'Укажи адрес',
    pendingReview: 'На проверке',
    awaitingPayment: 'Ожидает оплаты',
    awaitingCashConfirmation: 'Ожидает наличные',
    paid: 'Оплачен',
    confirmed: 'В работе',
    fulfilled: 'Выполнен',
    canceled: 'Отменён',
    expired: 'Истёк',
  },
  uk: {
    itemUnavailable:
      'Товар або вибрана кількість більше недоступні. Онови кошик і скоригуй кількість.',
    checkoutConflict:
      'Склад кошика або умови доставки змінилися. Перевір оновлені дані перед оформленням.',
    loadedProducts: 'Завантажено товарів: {count}',
    removeItem: 'Видалити товар',
    resumeCheckout: 'Продовжити оформлення',
    retryCheckout: 'Перевірити й повторити замовлення',
    checkoutUncertain:
      'Результат попередньої спроби невідомий. Перевір його повтором замовлення. Зміна кошика тимчасово недоступна; повтор не створить друге замовлення.',
    closeCheckoutPrompt:
      'Закрити оформлення? Введені дані збережуться до закриття застосунку.',
    keepEditing: 'Продовжити введення',
    orderDetails: 'Деталі замовлення',
    orderState: 'Статус замовлення',
    orderItems: 'Склад замовлення',
    refresh: 'Оновити',
    loadMoreOrders: 'Завантажити ще замовлення',
    orderUpdatedAt: 'Оновлено: {date}',
    deliveryPending: 'Очікує підготовки',
    deliveryReady: 'Готове до видачі',
    deliveryShipped: 'Відправлене',
    deliveryDelivered: 'Доставлене',
    deliveryCanceled: 'Доставку скасовано',
    paymentPending: 'Оплату не підтверджено',
    paymentFailed: 'Помилка оплати',
    paymentCanceled: 'Оплату скасовано',
    refunded: 'Повернено',
    connectingStore: 'Підключаємо магазин',
    telegramRequiredTitle: 'Відкрий магазин у Telegram',
    telegramRequiredDescription: 'Для входу потрібна захищена сесія Telegram.',
    loginFailed: 'Не вдалося увійти',
    checkingAccess: 'Перевіряємо доступ',
    profileFailed: 'Не вдалося отримати профіль',
    retry: 'Повторити',
    blockedTitle: 'Доступ обмежено',
    blockedDescription:
      'Звернися до адміністратора, щоб уточнити статус доступу.',
    agePendingTitle: 'Перевірка віку',
    agePendingDescription:
      'Код прийнято. Після підтвердження доступу каталог відкриється автоматично.',
    ageRejectedTitle: 'Доступ не підтверджено',
    ageRejectedDescription: 'Щоб уточнити статус, звернися до адміністратора.',
    accessCode: 'Код доступу',
    accessCodeDescription: 'Введи персональний код, який видав адміністратор.',
    code: 'Код',
    codePlaceholder: 'XXXX-XXXX-XXXX',
    invalidAccessCode: 'Введи код доступу повністю',
    activate: 'Активувати',
    activatingAccess: 'Перевіряємо код доступу',
    updatingCart: 'Оновлюємо кошик',
    clearingCart: 'Очищаємо кошик',
    savingLanguage: 'Зберігаємо мову',
    savingNotifications: 'Зберігаємо налаштування сповіщень',
    creatingOrder: 'Створюємо замовлення',
    creatingPayment: 'Готуємо оплату',
    greeting: 'Вітаємо, {name}',
    personalShop: 'Особистий магазин',
    openCart: 'Відкрити кошик',
    closeNotice: 'Закрити сповіщення',
    catalog: 'Каталог',
    home: 'Головна',
    cart: 'Кошик',
    orders: 'Замовлення',
    settings: 'Налаштування',
    account: 'Акаунт',
    accountDescription: 'Мова та параметри профілю',
    accountSection: 'Профіль',
    notifications: 'Сповіщення',
    notificationsDescription: 'Статуси замовлень, оплати та доставки',
    addToHomeScreen: 'На головний екран',
    homeScreenDescription: 'Додати значок VEYRO на телефон',
    homeScreenAdded: 'Значок уже додано',
    homeScreenAddedDescription: 'VEYRO на головному екрані телефона',
    homeScreenPrompt: 'Підтвердьте додавання у вікні Telegram.',
    homeScreenFailed: 'Не вдалося відкрити вікно додавання. Спробуйте ще раз.',
    helpSection: 'Допомога',
    support: 'Зв’язок із підтримкою',
    supportDescription: 'Допоможемо із замовленням або оплатою',
    feedback: 'Залишити відгук',
    feedbackDescription: 'Розкажи, що можна покращити',
    language: 'Мова',
    orderNotifications: 'Сповіщення про замовлення',
    orderNotificationsDescription:
      'Зміни статусу замовлення, оплати та доставки',
    notificationsSaved: 'Налаштування сповіщень оновлено',
    supportUnavailable: 'Посилання на підтримку ще не налаштовано',
    feedbackUnavailable: 'Посилання для відгуків ще не налаштовано',
    interfaceLanguage: 'Мова інтерфейсу',
    interfaceLanguageDescription:
      'Зміну буде збережено для наступних відкриттів Mini App.',
    languageSaved: 'Мову інтерфейсу оновлено',
    devices: 'Пристрої',
    collection: 'Колекція',
    collectionDescription: 'Усе починається з деталей.',
    browseCatalog: 'Переглянути каталог',
    allProducts: 'Усі товари',
    inStock: 'У наявності',
    outOfStock: 'Немає в наявності',
    inCart: 'У кошику: {quantity}',
    unavailable: 'Недоступно',
    back: 'Назад',
    close: 'Закрити',
    variant: 'Варіант',
    remaining: 'Залишилося: {quantity}',
    price: 'Ціна',
    addAnother: 'Ще один',
    addToCart: 'До кошика',
    loadingCatalog: 'Завантажуємо каталог',
    catalogEmpty: 'Каталог поки порожній',
    catalogEmptyDescription: 'Нові позиції з’являться тут після публікації.',
    loadingCart: 'Завантажуємо кошик',
    cartItems: 'Товари',
    clear: 'Очистити',
    cartEmpty: 'Кошик порожній',
    cartEmptyDescription: 'Обери варіант у каталозі, і він з’явиться тут.',
    decreaseQuantity: 'Зменшити кількість',
    increaseQuantity: 'Збільшити кількість',
    checkout: 'Оформити замовлення',
    checkoutTitle: 'Оформлення',
    delivery: 'Доставка',
    loadingDelivery: 'Завантажуємо способи доставки',
    recipient: 'Одержувач',
    name: 'Ім’я',
    phone: 'Телефон',
    address: 'Адреса',
    payment: 'Оплата',
    crypto: 'Криптовалюта',
    cryptoDescription: 'Оплата після підтвердження замовлення',
    cash: 'Готівка',
    cashDescription: 'Підтверджується адміністратором',
    total: 'Разом',
    confirmOrder: 'Підтвердити замовлення',
    history: 'Історія',
    loadingOrders: 'Завантажуємо замовлення',
    ordersEmpty: 'Замовлень ще немає',
    ordersEmptyDescription:
      'Оформлені замовлення та їхні статуси з’являться тут.',
    order: 'Замовлення {id}',
    orderCreatedAt: 'Оформлено: {date}',
    trackingNumber: 'Трек-номер: {number}',
    goToPayment: 'Перейти до оплати',
    imageUnavailable: 'зображення недоступне',
    productPhotos: 'Фотографії: {title}',
    previousPhoto: 'Попереднє фото',
    nextPhoto: 'Наступне фото',
    photoPosition: 'Фото {current} із {total}',
    searchProducts: 'Пошук товарів і варіантів',
    clearSearch: 'Очистити пошук',
    availabilityFilter: 'Наявність товарів',
    allFilter: 'Усі',
    sortProducts: 'Порядок товарів',
    sortDefault: 'За замовчуванням',
    sortPriceAsc: 'Спочатку дешевші',
    sortPriceDesc: 'Спочатку дорожчі',
    sortName: 'За назвою',
    noSearchResults: 'Нічого не знайдено',
    noSearchResultsDescription: 'Спробуй іншу назву або зміни фільтр.',
    resetFilters: 'Скинути фільтри',
    loadMoreProducts: 'Завантажити ще',
    fromPrice: 'від {price}',
    openProduct: 'Відкрити товар: {title}',
    openPhoto: 'Відкрити фото {current}',
    zoomIn: 'Збільшити',
    zoomOut: 'Зменшити',
    loadingPhoto: 'Завантажуємо фотографію',
    photoViewerLoadError:
      'Не вдалося відкрити перегляд фото. Онови застосунок і спробуй ще раз.',
    sessionExpired: 'Сесія завершилася. Відкрий Mini App знову.',
    accessNotConfirmed: 'Доступ до цієї дії ще не підтверджено.',
    tooManyAttempts: 'Забагато спроб. Зачекай трохи.',
    serviceUnavailable: 'Сервіс тимчасово недоступний. Повтори пізніше.',
    unknownError: 'Щось пішло не так. Повтори спробу.',
    chooseDelivery: 'Обери спосіб доставки',
    recipientRequired: 'Вкажи одержувача',
    phoneRequired: 'Вкажи телефон',
    addressRequired: 'Вкажи адресу',
    pendingReview: 'На перевірці',
    awaitingPayment: 'Очікує оплати',
    awaitingCashConfirmation: 'Очікує готівку',
    paid: 'Оплачено',
    confirmed: 'В роботі',
    fulfilled: 'Виконано',
    canceled: 'Скасовано',
    expired: 'Термін минув',
  },
  en: {
    itemUnavailable:
      'The item or selected quantity is no longer available. Refresh your cart and adjust the quantity.',
    checkoutConflict:
      'Your cart or delivery options have changed. Check the updated information before checkout.',
    loadedProducts: 'Loaded products: {count}',
    removeItem: 'Remove item',
    resumeCheckout: 'Resume checkout',
    retryCheckout: 'Check and retry order',
    checkoutUncertain:
      'The previous result is unknown. Check it by retrying the order. Cart changes are temporarily unavailable; retrying will not create a second order.',
    closeCheckoutPrompt:
      'Close checkout? Your entries will remain until you close the app.',
    keepEditing: 'Keep editing',
    orderDetails: 'Order details',
    orderState: 'Order status',
    orderItems: 'Order items',
    refresh: 'Refresh',
    loadMoreOrders: 'Load more orders',
    orderUpdatedAt: 'Updated: {date}',
    deliveryPending: 'Awaiting preparation',
    deliveryReady: 'Ready for collection',
    deliveryShipped: 'Shipped',
    deliveryDelivered: 'Delivered',
    deliveryCanceled: 'Delivery canceled',
    paymentPending: 'Payment not confirmed',
    paymentFailed: 'Payment failed',
    paymentCanceled: 'Payment canceled',
    refunded: 'Refunded',
    connectingStore: 'Connecting to the shop',
    telegramRequiredTitle: 'Open the shop in Telegram',
    telegramRequiredDescription:
      'A secure Telegram session is required to sign in.',
    loginFailed: 'Could not sign in',
    checkingAccess: 'Checking access',
    profileFailed: 'Could not load profile',
    retry: 'Try again',
    blockedTitle: 'Access restricted',
    blockedDescription:
      'Contact the administrator to clarify your access status.',
    agePendingTitle: 'Age verification',
    agePendingDescription:
      'Your code was accepted. The catalogue will open once access is confirmed.',
    ageRejectedTitle: 'Access not confirmed',
    ageRejectedDescription: 'Contact the administrator to clarify your status.',
    accessCode: 'Access code',
    accessCodeDescription:
      'Enter the personal code issued by the administrator.',
    code: 'Code',
    codePlaceholder: 'XXXX-XXXX-XXXX',
    invalidAccessCode: 'Enter the complete access code',
    activate: 'Activate',
    activatingAccess: 'Checking access code',
    updatingCart: 'Updating cart',
    clearingCart: 'Clearing cart',
    savingLanguage: 'Saving language',
    savingNotifications: 'Saving notification settings',
    creatingOrder: 'Creating order',
    creatingPayment: 'Preparing payment',
    greeting: 'Hi, {name}',
    personalShop: 'Personal shop',
    openCart: 'Open cart',
    closeNotice: 'Dismiss notification',
    catalog: 'Catalogue',
    home: 'Home',
    cart: 'Cart',
    orders: 'Orders',
    settings: 'Settings',
    account: 'Account',
    accountDescription: 'Language and profile preferences',
    accountSection: 'Profile',
    notifications: 'Notifications',
    notificationsDescription: 'Order, payment and delivery updates',
    addToHomeScreen: 'Add to home screen',
    homeScreenDescription: 'Add the VEYRO icon to your phone',
    homeScreenAdded: 'Icon already added',
    homeScreenAddedDescription: 'VEYRO is on your phone’s home screen',
    homeScreenPrompt: 'Confirm adding the icon in Telegram.',
    homeScreenFailed: 'Could not open the prompt. Please try again.',
    helpSection: 'Help',
    support: 'Contact support',
    supportDescription: 'Get help with an order or payment',
    feedback: 'Leave feedback',
    feedbackDescription: 'Tell us what we can improve',
    language: 'Language',
    orderNotifications: 'Order notifications',
    orderNotificationsDescription: 'Order, payment and delivery status changes',
    notificationsSaved: 'Notification settings updated',
    supportUnavailable: 'The support link has not been configured yet',
    feedbackUnavailable: 'The feedback link has not been configured yet',
    interfaceLanguage: 'Interface language',
    interfaceLanguageDescription:
      'This choice will be saved for future Mini App sessions.',
    languageSaved: 'Interface language updated',
    devices: 'Devices',
    collection: 'Collection',
    collectionDescription: 'It all starts with the details.',
    browseCatalog: 'Explore collection',
    allProducts: 'All products',
    inStock: 'In stock',
    outOfStock: 'Out of stock',
    inCart: 'In cart: {quantity}',
    unavailable: 'Unavailable',
    back: 'Back',
    close: 'Close',
    variant: 'Variant',
    remaining: 'Left: {quantity}',
    price: 'Price',
    addAnother: 'Add one more',
    addToCart: 'Add to cart',
    loadingCatalog: 'Loading catalogue',
    catalogEmpty: 'The catalogue is empty',
    catalogEmptyDescription: 'New items will appear here after publication.',
    loadingCart: 'Loading cart',
    cartItems: 'Items',
    clear: 'Clear',
    cartEmpty: 'Your cart is empty',
    cartEmptyDescription:
      'Choose a variant in the catalogue and it will appear here.',
    decreaseQuantity: 'Decrease quantity',
    increaseQuantity: 'Increase quantity',
    checkout: 'Checkout',
    checkoutTitle: 'Checkout',
    delivery: 'Delivery',
    loadingDelivery: 'Loading delivery methods',
    recipient: 'Recipient',
    name: 'Name',
    phone: 'Phone',
    address: 'Address',
    payment: 'Payment',
    crypto: 'Cryptocurrency',
    cryptoDescription: 'Pay after the order is confirmed',
    cash: 'Cash',
    cashDescription: 'Confirmed by an administrator',
    total: 'Total',
    confirmOrder: 'Confirm order',
    history: 'History',
    loadingOrders: 'Loading orders',
    ordersEmpty: 'No orders yet',
    ordersEmptyDescription:
      'Placed orders and their statuses will appear here.',
    order: 'Order {id}',
    orderCreatedAt: 'Placed: {date}',
    trackingNumber: 'Tracking number: {number}',
    goToPayment: 'Go to payment',
    imageUnavailable: 'image unavailable',
    productPhotos: 'Photos: {title}',
    previousPhoto: 'Previous photo',
    nextPhoto: 'Next photo',
    photoPosition: 'Photo {current} of {total}',
    searchProducts: 'Search products and variants',
    clearSearch: 'Clear search',
    availabilityFilter: 'Product availability',
    allFilter: 'All',
    sortProducts: 'Sort products',
    sortDefault: 'Default order',
    sortPriceAsc: 'Price: low to high',
    sortPriceDesc: 'Price: high to low',
    sortName: 'Name',
    noSearchResults: 'No matches found',
    noSearchResultsDescription: 'Try another name or change the filter.',
    resetFilters: 'Reset filters',
    loadMoreProducts: 'Load more',
    fromPrice: 'from {price}',
    openProduct: 'Open product: {title}',
    openPhoto: 'Open photo {current}',
    zoomIn: 'Zoom in',
    zoomOut: 'Zoom out',
    loadingPhoto: 'Loading photo',
    photoViewerLoadError:
      'Unable to open the photo viewer. Refresh the app and try again.',
    sessionExpired: 'Your session expired. Reopen the Mini App.',
    accessNotConfirmed: 'Access to this action has not been confirmed yet.',
    tooManyAttempts: 'Too many attempts. Please wait a moment.',
    serviceUnavailable:
      'The service is temporarily unavailable. Try again later.',
    unknownError: 'Something went wrong. Try again.',
    chooseDelivery: 'Choose a delivery method',
    recipientRequired: 'Enter the recipient',
    phoneRequired: 'Enter the phone number',
    addressRequired: 'Enter the address',
    pendingReview: 'Under review',
    awaitingPayment: 'Awaiting payment',
    awaitingCashConfirmation: 'Awaiting cash payment',
    paid: 'Paid',
    confirmed: 'In progress',
    fulfilled: 'Completed',
    canceled: 'Canceled',
    expired: 'Expired',
  },
  de: {
    itemUnavailable:
      'Der Artikel oder die gewählte Menge ist nicht mehr verfügbar. Aktualisiere den Warenkorb und passe die Menge an.',
    checkoutConflict:
      'Dein Warenkorb oder die Lieferbedingungen haben sich geändert. Prüfe die aktualisierten Angaben vor der Bestellung.',
    loadedProducts: 'Geladene Produkte: {count}',
    removeItem: 'Artikel entfernen',
    resumeCheckout: 'Bestellung fortsetzen',
    retryCheckout: 'Bestellung prüfen und wiederholen',
    checkoutUncertain:
      'Das vorherige Ergebnis ist unbekannt. Prüfe es durch Wiederholen der Bestellung. Änderungen am Warenkorb sind vorübergehend gesperrt; es wird keine zweite Bestellung erstellt.',
    closeCheckoutPrompt:
      'Bestellung schließen? Deine Angaben bleiben bis zum Schließen der App erhalten.',
    keepEditing: 'Weiter bearbeiten',
    orderDetails: 'Bestelldetails',
    orderState: 'Bestellstatus',
    orderItems: 'Bestellte Artikel',
    refresh: 'Aktualisieren',
    loadMoreOrders: 'Weitere Bestellungen laden',
    orderUpdatedAt: 'Aktualisiert: {date}',
    deliveryPending: 'Wartet auf Vorbereitung',
    deliveryReady: 'Abholbereit',
    deliveryShipped: 'Versendet',
    deliveryDelivered: 'Zugestellt',
    deliveryCanceled: 'Lieferung storniert',
    paymentPending: 'Zahlung nicht bestätigt',
    paymentFailed: 'Zahlung fehlgeschlagen',
    paymentCanceled: 'Zahlung storniert',
    refunded: 'Erstattet',
    connectingStore: 'Shop wird verbunden',
    telegramRequiredTitle: 'Öffne den Shop in Telegram',
    telegramRequiredDescription:
      'Für die Anmeldung wird eine sichere Telegram-Sitzung benötigt.',
    loginFailed: 'Anmeldung nicht möglich',
    checkingAccess: 'Zugang wird geprüft',
    profileFailed: 'Profil konnte nicht geladen werden',
    retry: 'Erneut versuchen',
    blockedTitle: 'Zugang eingeschränkt',
    blockedDescription:
      'Wende dich an die Administration, um deinen Zugangsstatus zu klären.',
    agePendingTitle: 'Altersprüfung',
    agePendingDescription:
      'Der Code wurde akzeptiert. Der Katalog öffnet sich nach der Bestätigung.',
    ageRejectedTitle: 'Zugang nicht bestätigt',
    ageRejectedDescription:
      'Wende dich an die Administration, um deinen Status zu klären.',
    accessCode: 'Zugangscode',
    accessCodeDescription:
      'Gib den persönlichen Code ein, den die Administration ausgegeben hat.',
    code: 'Code',
    codePlaceholder: 'XXXX-XXXX-XXXX',
    invalidAccessCode: 'Gib den Zugangscode vollständig ein',
    activate: 'Aktivieren',
    activatingAccess: 'Zugangscode wird geprüft',
    updatingCart: 'Warenkorb wird aktualisiert',
    clearingCart: 'Warenkorb wird geleert',
    savingLanguage: 'Sprache wird gespeichert',
    savingNotifications: 'Benachrichtigungen werden gespeichert',
    creatingOrder: 'Bestellung wird erstellt',
    creatingPayment: 'Zahlung wird vorbereitet',
    greeting: 'Hallo, {name}',
    personalShop: 'Persönlicher Shop',
    openCart: 'Warenkorb öffnen',
    closeNotice: 'Hinweis schließen',
    catalog: 'Katalog',
    home: 'Startseite',
    cart: 'Warenkorb',
    orders: 'Bestellungen',
    settings: 'Einstellungen',
    account: 'Konto',
    accountDescription: 'Sprache und Profileinstellungen',
    accountSection: 'Profil',
    notifications: 'Benachrichtigungen',
    notificationsDescription: 'Updates zu Bestellung, Zahlung und Lieferung',
    addToHomeScreen: 'Zum Startbildschirm hinzufügen',
    homeScreenDescription: 'VEYRO-Symbol auf deinem Smartphone hinzufügen',
    homeScreenAdded: 'Symbol bereits hinzugefügt',
    homeScreenAddedDescription: 'VEYRO ist auf deinem Startbildschirm',
    homeScreenPrompt: 'Bestätige das Hinzufügen in Telegram.',
    homeScreenFailed:
      'Das Fenster konnte nicht geöffnet werden. Versuche es erneut.',
    helpSection: 'Hilfe',
    support: 'Support kontaktieren',
    supportDescription: 'Hilfe bei Bestellung oder Zahlung',
    feedback: 'Feedback geben',
    feedbackDescription: 'Sag uns, was wir verbessern können',
    language: 'Sprache',
    orderNotifications: 'Bestellbenachrichtigungen',
    orderNotificationsDescription:
      'Änderungen bei Bestellung, Zahlung und Lieferung',
    notificationsSaved: 'Benachrichtigungseinstellungen aktualisiert',
    supportUnavailable: 'Der Support-Link ist noch nicht eingerichtet',
    feedbackUnavailable: 'Der Feedback-Link ist noch nicht eingerichtet',
    interfaceLanguage: 'Sprache der Oberfläche',
    interfaceLanguageDescription:
      'Die Auswahl wird für künftige Mini-App-Sitzungen gespeichert.',
    languageSaved: 'Sprache der Oberfläche aktualisiert',
    devices: 'Geräte',
    collection: 'Kollektion',
    collectionDescription: 'Alles beginnt mit den Details.',
    browseCatalog: 'Kollektion ansehen',
    allProducts: 'Alle Produkte',
    inStock: 'Verfügbar',
    outOfStock: 'Nicht verfügbar',
    inCart: 'Im Warenkorb: {quantity}',
    unavailable: 'Nicht verfügbar',
    back: 'Zurück',
    close: 'Schließen',
    variant: 'Variante',
    remaining: 'Verbleibend: {quantity}',
    price: 'Preis',
    addAnother: 'Noch eins',
    addToCart: 'In den Warenkorb',
    loadingCatalog: 'Katalog wird geladen',
    catalogEmpty: 'Der Katalog ist leer',
    catalogEmptyDescription:
      'Neue Artikel erscheinen hier nach der Veröffentlichung.',
    loadingCart: 'Warenkorb wird geladen',
    cartItems: 'Artikel',
    clear: 'Leeren',
    cartEmpty: 'Der Warenkorb ist leer',
    cartEmptyDescription:
      'Wähle eine Variante im Katalog, dann erscheint sie hier.',
    decreaseQuantity: 'Menge verringern',
    increaseQuantity: 'Menge erhöhen',
    checkout: 'Bestellen',
    checkoutTitle: 'Bestellung',
    delivery: 'Lieferung',
    loadingDelivery: 'Lieferoptionen werden geladen',
    recipient: 'Empfänger',
    name: 'Name',
    phone: 'Telefon',
    address: 'Adresse',
    payment: 'Zahlung',
    crypto: 'Kryptowährung',
    cryptoDescription: 'Zahlung nach Bestätigung der Bestellung',
    cash: 'Barzahlung',
    cashDescription: 'Wird von der Administration bestätigt',
    total: 'Gesamt',
    confirmOrder: 'Bestellung bestätigen',
    history: 'Verlauf',
    loadingOrders: 'Bestellungen werden geladen',
    ordersEmpty: 'Noch keine Bestellungen',
    ordersEmptyDescription:
      'Aufgegebene Bestellungen und ihre Status erscheinen hier.',
    order: 'Bestellung {id}',
    orderCreatedAt: 'Erstellt: {date}',
    trackingNumber: 'Sendungsnummer: {number}',
    goToPayment: 'Zur Zahlung',
    imageUnavailable: 'Bild nicht verfügbar',
    productPhotos: 'Fotos: {title}',
    previousPhoto: 'Vorheriges Foto',
    nextPhoto: 'Nächstes Foto',
    photoPosition: 'Foto {current} von {total}',
    searchProducts: 'Produkte und Varianten suchen',
    clearSearch: 'Suche löschen',
    availabilityFilter: 'Produktverfügbarkeit',
    allFilter: 'Alle',
    sortProducts: 'Produkte sortieren',
    sortDefault: 'Standardsortierung',
    sortPriceAsc: 'Preis aufsteigend',
    sortPriceDesc: 'Preis absteigend',
    sortName: 'Name',
    noSearchResults: 'Keine Treffer gefunden',
    noSearchResultsDescription:
      'Versuche einen anderen Namen oder ändere den Filter.',
    resetFilters: 'Filter zurücksetzen',
    loadMoreProducts: 'Mehr laden',
    fromPrice: 'ab {price}',
    openProduct: 'Produkt öffnen: {title}',
    openPhoto: 'Foto {current} öffnen',
    zoomIn: 'Vergrößern',
    zoomOut: 'Verkleinern',
    loadingPhoto: 'Foto wird geladen',
    photoViewerLoadError:
      'Die Fotoansicht konnte nicht geöffnet werden. Lade die App neu und versuche es erneut.',
    sessionExpired: 'Deine Sitzung ist abgelaufen. Öffne die Mini App erneut.',
    accessNotConfirmed:
      'Der Zugang zu dieser Aktion wurde noch nicht bestätigt.',
    tooManyAttempts: 'Zu viele Versuche. Bitte warte einen Moment.',
    serviceUnavailable:
      'Der Dienst ist vorübergehend nicht verfügbar. Versuche es später erneut.',
    unknownError: 'Etwas ist schiefgelaufen. Versuche es erneut.',
    chooseDelivery: 'Wähle eine Liefermethode',
    recipientRequired: 'Empfänger eingeben',
    phoneRequired: 'Telefonnummer eingeben',
    addressRequired: 'Adresse eingeben',
    pendingReview: 'Wird geprüft',
    awaitingPayment: 'Zahlung ausstehend',
    awaitingCashConfirmation: 'Barzahlung ausstehend',
    paid: 'Bezahlt',
    confirmed: 'In Bearbeitung',
    fulfilled: 'Abgeschlossen',
    canceled: 'Storniert',
    expired: 'Abgelaufen',
  },
}

const locales: Record<AppLanguage, string> = {
  ru: 'ru-RU',
  uk: 'uk-UA',
  en: 'en-GB',
  de: 'de-DE',
}

type Variables = Record<string, string | number>

export interface Translator {
  language: AppLanguage
  t: (key: keyof Messages, variables?: Variables) => string
  formatMoney: (amount: number, currency: string) => string
  variants: (count: number) => string
  orderStatus: (status: string) => string
  paymentMethod: (method: PaymentMethod) => string
}

function buildTranslator(language: AppLanguage): Translator {
  const t = (key: keyof Messages, variables: Variables = {}) =>
    messages[language][key].replace(/\{(\w+)\}/g, (_, variable: string) =>
      String(variables[variable] ?? `{${variable}}`),
    )

  return {
    language,
    t,
    formatMoney: (amount, currency) =>
      new Intl.NumberFormat(locales[language], {
        style: 'currency',
        currency,
        maximumFractionDigits: 2,
      }).format(amount / 100),
    variants: (count) => {
      if (language === 'en') {
        return count === 1 ? 'variant' : 'variants'
      }
      if (language === 'de') {
        return count === 1 ? 'Variante' : 'Varianten'
      }
      if (language === 'uk') {
        const remainder = count % 10
        const tens = count % 100
        if (remainder === 1 && tens !== 11) return 'варіант'
        if (remainder >= 2 && remainder <= 4 && (tens < 12 || tens > 14))
          return 'варіанти'
        return 'варіантів'
      }
      const remainder = count % 10
      const tens = count % 100
      if (remainder === 1 && tens !== 11) return 'вариант'
      if (remainder >= 2 && remainder <= 4 && (tens < 12 || tens > 14))
        return 'варианта'
      return 'вариантов'
    },
    orderStatus: (status) => {
      const keys: Record<string, keyof Messages> = {
        pending_review: 'pendingReview',
        awaiting_payment: 'awaitingPayment',
        pending_payment: 'awaitingPayment',
        awaiting_cash_confirmation: 'awaitingCashConfirmation',
        paid: 'paid',
        confirmed: 'confirmed',
        fulfilled: 'fulfilled',
        canceled: 'canceled',
        expired: 'expired',
      }
      return keys[status] ? t(keys[status]) : status
    },
    paymentMethod: (method) => t(method === 'crypto' ? 'crypto' : 'cash'),
  }
}

const I18nContext = createContext<Translator | null>(null)

export function I18nProvider({
  language,
  children,
}: {
  language: AppLanguage
  children: ReactNode
}) {
  const value = useMemo(() => buildTranslator(language), [language])
  return createElement(I18nContext.Provider, { value }, children)
}

export function useI18n(): Translator {
  const value = useContext(I18nContext)
  if (value === null) {
    throw new Error('useI18n must be used inside I18nProvider')
  }
  return value
}

export function normalizeLanguage(
  value: string | null | undefined,
): AppLanguage | null {
  const language = value?.toLowerCase().split('-')[0]
  return appLanguages.find((item) => item === language) ?? null
}

export function fallbackTranslator(language: AppLanguage = 'ru'): Translator {
  return buildTranslator(language)
}
