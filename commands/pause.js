const { SlashCommandBuilder } = require('@discordjs/builders');
const { queue } = require('../queueMap.js');

module.exports = {
	data: new SlashCommandBuilder()
		.setName('pause')
		.setDescription('Pauses/unpauses the music player.'),
	async execute(interaction) {
        function serverQueue() { return queue.get(interaction.guildId); }
        const memberVoiceChannel = interaction.member.voice.channel;

        if (!serverQueue()){
            await interaction.reply({content:':x: I must be in a voice channel to use this command.', ephemeral:false});
        }else if((memberVoiceChannel && (serverQueue().voiceChannel.id != memberVoiceChannel.id)) || !memberVoiceChannel){
            await interaction.reply({content:':x: You must be in my voice channel to use this command.', ephemeral:false});
        } else{
            const { player } = require('./play.js');
            if (serverQueue().playing == true){
                serverQueue().playing = false;
                player.pause();
                await interaction.reply({content:':pause_button: Player paused.', ephemeral:false});
            }else{
                serverQueue().playing = true;
                player.unpause();
                await interaction.reply({content:':arrow_forward: Player unpaused.', ephemeral:false});
            }
            
        
        }
		
	},
};