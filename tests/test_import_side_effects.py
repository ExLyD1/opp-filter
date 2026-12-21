def test_entrypoints_import_without_network():
    import oppfilter.bot.__main__
    import oppfilter.collector
    import oppfilter.llm
    import oppfilter.worker

    assert oppfilter.llm._client is None
