from validators import is_valid_title


def test_normal_title_is_valid():
    # Arrange: make a normal title
    title = "Club Championship 2026"
    # Act: call the function
    result = is_valid_title(title)
    # Assert: a normal title SHOULD be valid
    assert result is True


def test_empty_title_is_not_valid():
    # Arrange: make an EMPTY title
    title = ""
    # Act: call the function
    result = is_valid_title(title)
    # Assert: an empty title should NOT be valid
    assert result is False


def test_title_of_only_spaces_is_not_valid():
    # Arrange: a title that is nothing but spaces
    title = "     "
    # Act
    result = is_valid_title(title)
    # Assert: only spaces counts as empty, so NOT valid
    assert result is False


def test_title_of_199_characters_is_valid():
    # Arrange: one under the limit
    title = "a" * 199
    # Act
    result = is_valid_title(title)
    # Assert: under 200 SHOULD be valid
    assert result is True


def test_title_of_200_characters_is_valid():
    # Arrange: exactly on the limit
    title = "a" * 200
    # Act
    result = is_valid_title(title)
    # Assert: the spec says 200 is allowed
    assert result is True


def test_title_of_201_characters_is_not_valid():
    # Arrange: one over the limit
    title = "a" * 201
    # Act
    result = is_valid_title(title)
    # Assert: over 200 should NOT be valid
    assert result is False
