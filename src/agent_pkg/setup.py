from setuptools import find_packages, setup

package_name = 'agent_pkg'

setup(
    name=package_name,
    version='0.2.0',
    packages=find_packages(exclude=['test']),
    package_data={'agent_pkg.testing.evaluation': ['*.json']},
    install_requires=[
        'ai_interfaces',
        'groq',
        'httpx>=0.28,<1',
        'python-dotenv',
    ],
    zip_safe=True,
    maintainer='lilieay',
    maintainer_email='lilieay@todo.todo',
    description='Intent and subtitle pipeline over WebSocket transport',
    license='MIT',
    extras_require={
        'test': [
            'pytest',
        ],
    },
    entry_points={
        'console_scripts': [
            'intent_node = agent_pkg.intent_node:main',
            'mock_robot = agent_pkg.testing.mock_robot:main',
            'intent_evaluate = agent_pkg.testing.intent_evaluation:main',
            'text_input_node = agent_pkg.testing.text_input_node:main',
            'subtitle_node = agent_pkg.subtitle_node:main',
            'subtitle_input_node = agent_pkg.testing.subtitle_input_node:main',
        ],
    },
)
